#include "input_analyzer.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>
#include <vector>

namespace voicer {

namespace {

constexpr double kPi = 3.14159265358979323846;

double linear_to_db(double lin) {
    return 20.0 * std::log10(std::max(lin, 1e-7));
}

// Second-order biquad bandpass filter used purely for offline/rolling band energy metering.
struct SimpleBiquad {
    double b0 = 1.0, b1 = 0.0, b2 = 0.0, a1 = 0.0, a2 = 0.0;
    double z1 = 0.0, z2 = 0.0;

    void configure_bandpass(double fs, double f0, double q) {
        double w0 = 2.0 * kPi * std::min(f0, fs * 0.45) / fs;
        double alpha = std::sin(w0) / (2.0 * std::max(q, 0.25));
        double a0 = 1.0 + alpha;
        b0 = alpha / a0;
        b1 = 0.0;
        b2 = -alpha / a0;
        a1 = (-2.0 * std::cos(w0)) / a0;
        a2 = (1.0 - alpha) / a0;
        z1 = 0.0;
        z2 = 0.0;
    }

    double process_sample(double x) {
        double y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2;
        z2 = b2 * x - a2 * y;
        return y;
    }

    double measure_rms(const float* x, size_t n) {
        z1 = 0.0;
        z2 = 0.0;
        double sum_sq = 0.0;
        for (size_t i = 0; i < n; ++i) {
            double y = process_sample(static_cast<double>(x[i]));
            sum_sq += y * y;
        }
        return std::sqrt(sum_sq / std::max<size_t>(n, 1));
    }
};

double percentile_sorted(const std::vector<double>& sorted, double p) {
    if (sorted.empty()) {
        return 0.0;
    }
    double idx = p * static_cast<double>(sorted.size() - 1);
    size_t lo = static_cast<size_t>(std::floor(idx));
    size_t hi = static_cast<size_t>(std::ceil(idx));
    double frac = idx - static_cast<double>(lo);
    return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
}

// YIN pitch detector on a single frame of mono audio. Returns 0.0 if unvoiced.
double estimate_yin_f0(const float* frame, size_t frame_len, double fs, double fmin, double fmax) {
    size_t tau_min = std::max<size_t>(2, static_cast<size_t>(std::floor(fs / fmax)));
    size_t tau_max = std::min<size_t>(frame_len / 2, static_cast<size_t>(std::ceil(fs / fmin)));
    if (tau_max <= tau_min + 2) {
        return 0.0;
    }

    std::vector<double> diff(tau_max + 1, 0.0);
    size_t window = frame_len - tau_max;
    for (size_t tau = 1; tau <= tau_max; ++tau) {
        double sum = 0.0;
        for (size_t j = 0; j < window; ++j) {
            double d = static_cast<double>(frame[j]) - static_cast<double>(frame[j + tau]);
            sum += d * d;
        }
        diff[tau] = sum;
    }

    std::vector<double> cmnd(tau_max + 1, 1.0);
    double running_sum = 0.0;
    for (size_t tau = 1; tau <= tau_max; ++tau) {
        running_sum += diff[tau];
        cmnd[tau] = (running_sum > 1e-12) ? (diff[tau] * static_cast<double>(tau) / running_sum) : 1.0;
    }

    constexpr double kThreshold = 0.18;
    size_t best_tau = 0;
    for (size_t tau = tau_min; tau <= tau_max; ++tau) {
        if (cmnd[tau] < kThreshold) {
            while (tau + 1 <= tau_max && cmnd[tau + 1] < cmnd[tau]) {
                ++tau;
            }
            best_tau = tau;
            break;
        }
    }

    if (best_tau == 0) {
        // Fallback: accept global minimum only if reasonably periodic (< 0.30)
        auto it = std::min_element(cmnd.begin() + static_cast<ptrdiff_t>(tau_min), cmnd.end());
        if (it != cmnd.end() && *it < 0.30) {
            best_tau = static_cast<size_t>(std::distance(cmnd.begin(), it));
        } else {
            return 0.0;
        }
    }

    double refined_tau = static_cast<double>(best_tau);
    if (best_tau > tau_min && best_tau < tau_max) {
        double s0 = cmnd[best_tau - 1];
        double s1 = cmnd[best_tau];
        double s2 = cmnd[best_tau + 1];
        double denom = 2.0 * (2.0 * s1 - s2 - s0);
        if (std::abs(denom) > 1e-12) {
            refined_tau += (s2 - s0) / denom;
        }
    }

    double f0 = fs / std::max(refined_tau, 1.0);
    if (f0 < fmin || f0 > fmax) {
        return 0.0;
    }
    return f0;
}

std::string classify_voice(double median_f0, double voiced_fraction) {
    if (voiced_fraction < 0.05 || median_f0 <= 1.0) {
        return "Unvoiced / Silent";
    }
    if (median_f0 < 120.0) {
        return "Deep Male";
    }
    if (median_f0 < 155.0) {
        return "Balanced Male";
    }
    if (median_f0 < 185.0) {
        return "Bright Male / Low Female";
    }
    if (median_f0 < 275.0) {
        return "Female";
    }
    return "Youth / Child";
}

} // namespace

InputProfile InputAnalyzer::analyze(const std::vector<float>& samples, double sample_rate) const {
    return analyze(samples.data(), samples.size(), sample_rate);
}

InputProfile InputAnalyzer::analyze(const float* samples, size_t num_samples, double sample_rate) const {
    InputProfile prof;
    prof.sample_rate = sample_rate;
    if (!samples || num_samples == 0 || sample_rate <= 0.0) {
        return prof;
    }
    prof.duration_s = static_cast<double>(num_samples) / sample_rate;

    // 1. Frame-level RMS for speech loudness & noise floor estimation (20 ms windows, 10 ms hop)
    size_t rms_win = std::max<size_t>(64, static_cast<size_t>(0.020 * sample_rate));
    size_t rms_hop = std::max<size_t>(32, rms_win / 2);
    std::vector<double> frame_rms_db;
    if (num_samples >= rms_win) {
        frame_rms_db.reserve((num_samples - rms_win) / rms_hop + 1);
        for (size_t i = 0; i + rms_win <= num_samples; i += rms_hop) {
            double sq = 0.0;
            for (size_t j = 0; j < rms_win; ++j) {
                double v = static_cast<double>(samples[i + j]);
                sq += v * v;
            }
            frame_rms_db.push_back(linear_to_db(std::sqrt(sq / static_cast<double>(rms_win))));
        }
    } else {
        double sq = 0.0;
        for (size_t j = 0; j < num_samples; ++j) {
            double v = static_cast<double>(samples[j]);
            sq += v * v;
        }
        frame_rms_db.push_back(linear_to_db(std::sqrt(sq / static_cast<double>(num_samples))));
    }

    std::vector<double> sorted_rms = frame_rms_db;
    std::sort(sorted_rms.begin(), sorted_rms.end());
    // 12th percentile captures steady background noise floor; 75th percentile captures active speech level
    prof.noise_floor_db = std::clamp(percentile_sorted(sorted_rms, 0.12), -90.0, -10.0);
    prof.speech_rms_db = std::clamp(percentile_sorted(sorted_rms, 0.75), -90.0, 0.0);

    // 2. Pitch tracking with YIN on 40 ms frames, 15 ms hop
    size_t pitch_win = std::max<size_t>(256, static_cast<size_t>(0.040 * sample_rate));
    size_t pitch_hop = std::max<size_t>(128, static_cast<size_t>(0.015 * sample_rate));
    double active_gate_db = std::min(prof.speech_rms_db - 18.0, std::max(prof.noise_floor_db + 5.0, -52.0));

    std::vector<double> f0_values;
    size_t total_pitch_frames = 0;
    if (num_samples >= pitch_win) {
        for (size_t i = 0; i + pitch_win <= num_samples; i += pitch_hop) {
            ++total_pitch_frames;
            double sq = 0.0;
            for (size_t j = 0; j < pitch_win; ++j) {
                double v = static_cast<double>(samples[i + j]);
                sq += v * v;
            }
            double rms_db = linear_to_db(std::sqrt(sq / static_cast<double>(pitch_win)));
            if (rms_db < active_gate_db) {
                continue;
            }
            double f0 = estimate_yin_f0(samples + i, pitch_win, sample_rate, 60.0, 480.0);
            if (f0 > 0.0) {
                f0_values.push_back(f0);
            }
        }
    }

    if (total_pitch_frames > 0) {
        prof.voiced_fraction = static_cast<double>(f0_values.size()) / static_cast<double>(total_pitch_frames);
    }

    if (!f0_values.empty()) {
        std::sort(f0_values.begin(), f0_values.end());
        prof.median_f0_hz = percentile_sorted(f0_values, 0.50);
        prof.f0_p10_hz = percentile_sorted(f0_values, 0.10);
        prof.f0_p90_hz = percentile_sorted(f0_values, 0.90);
        if (prof.f0_p10_hz > 1.0 && prof.f0_p90_hz > prof.f0_p10_hz) {
            prof.f0_spread_st = 12.0 * std::log2(prof.f0_p90_hz / prof.f0_p10_hz);
        }
    }

    // 3. Spectral band ratios relative to core speech mid-band (~900 Hz)
    SimpleBiquad mid_ref, warmth_bp, nasal_bp, presence_bp, sibilance_bp;
    mid_ref.configure_bandpass(sample_rate, 900.0, 0.9);
    warmth_bp.configure_bandpass(sample_rate, 140.0, 1.0);
    nasal_bp.configure_bandpass(sample_rate, 380.0, 1.4);
    presence_bp.configure_bandpass(sample_rate, 3000.0, 1.0);
    sibilance_bp.configure_bandpass(sample_rate, 6500.0, 1.5);

    double mid_rms = std::max(mid_ref.measure_rms(samples, num_samples), 1e-6);
    double mid_db = linear_to_db(mid_rms);

    prof.warmth_ratio_db = linear_to_db(warmth_bp.measure_rms(samples, num_samples)) - mid_db;
    prof.nasal_ratio_db = linear_to_db(nasal_bp.measure_rms(samples, num_samples)) - mid_db;
    prof.presence_ratio_db = linear_to_db(presence_bp.measure_rms(samples, num_samples)) - mid_db;
    if (sample_rate > 16000.0) {
        prof.sibilance_ratio_db = linear_to_db(sibilance_bp.measure_rms(samples, num_samples)) - mid_db;
    } else {
        prof.sibilance_ratio_db = -18.0;
    }

    // 4. Syllable-rate estimate via smoothed mid-band envelope peaks over active speech time
    double syllable_thresh_db = prof.speech_rms_db - 10.0;
    size_t peak_count = 0;
    size_t active_frames = 0;
    size_t min_peak_gap_frames = std::max<size_t>(1, static_cast<size_t>(0.110 / (static_cast<double>(rms_hop) / sample_rate)));
    size_t last_peak_idx = 0;
    bool armed = true;

    for (size_t i = 1; i + 1 < frame_rms_db.size(); ++i) {
        if (frame_rms_db[i] > active_gate_db) {
            ++active_frames;
        }
        if (frame_rms_db[i] > syllable_thresh_db &&
            frame_rms_db[i] >= frame_rms_db[i - 1] &&
            frame_rms_db[i] > frame_rms_db[i + 1]) {
            if (armed || (i - last_peak_idx) >= min_peak_gap_frames) {
                ++peak_count;
                last_peak_idx = i;
                armed = false;
            }
        } else if (frame_rms_db[i] < syllable_thresh_db - 3.0) {
            armed = true;
        }
    }

    double active_time_s = static_cast<double>(active_frames) * (static_cast<double>(rms_hop) / sample_rate);
    if (active_time_s > 0.25) {
        prof.speaking_rate_sps = static_cast<double>(peak_count) / active_time_s;
    }

    prof.voice_class = classify_voice(prof.median_f0_hz, prof.voiced_fraction);
    return prof;
}

} // namespace voicer
