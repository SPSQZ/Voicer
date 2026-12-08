#include "dsp_rack.hpp"

#include <algorithm>
#include <cmath>

namespace voicer {

namespace {

constexpr double kPi = 3.14159265358979323846;

inline float db_to_lin(float db) {
    return std::pow(10.0f, db / 20.0f);
}

inline float sanitize(float x) {
    return std::isfinite(x) ? x : 0.0f;
}

} // namespace

void DspRack::Biquad::set_highpass(double fs, double fc, double q) {
    double w0 = 2.0 * kPi * std::clamp(fc, 20.0, fs * 0.45) / fs;
    double cosw = std::cos(w0);
    double alpha = std::sin(w0) / (2.0 * std::max(q, 0.25));
    double a0 = 1.0 + alpha;
    b0 = static_cast<float>(((1.0 + cosw) * 0.5) / a0);
    b1 = static_cast<float>((-(1.0 + cosw)) / a0);
    b2 = b0;
    a1 = static_cast<float>((-2.0 * cosw) / a0);
    a2 = static_cast<float>((1.0 - alpha) / a0);
}

void DspRack::Biquad::set_peaking(double fs, double fc, double q, double gain_db) {
    double A = std::pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * kPi * std::clamp(fc, 20.0, fs * 0.45) / fs;
    double cosw = std::cos(w0);
    double alpha = std::sin(w0) / (2.0 * std::max(q, 0.25));
    double a0 = 1.0 + alpha / A;
    b0 = static_cast<float>((1.0 + alpha * A) / a0);
    b1 = static_cast<float>((-2.0 * cosw) / a0);
    b2 = static_cast<float>((1.0 - alpha * A) / a0);
    a1 = static_cast<float>((-2.0 * cosw) / a0);
    a2 = static_cast<float>((1.0 - alpha / A) / a0);
}

void DspRack::Biquad::set_lowshelf(double fs, double fc, double gain_db) {
    double A = std::pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * kPi * std::clamp(fc, 20.0, fs * 0.45) / fs;
    double cosw = std::cos(w0);
    double sinw = std::sin(w0);
    double alpha = sinw * 0.5 * std::sqrt(2.0);
    double two_sqrtA_alpha = 2.0 * std::sqrt(A) * alpha;
    double a0 = (A + 1.0) + (A - 1.0) * cosw + two_sqrtA_alpha;
    b0 = static_cast<float>((A * ((A + 1.0) - (A - 1.0) * cosw + two_sqrtA_alpha)) / a0);
    b1 = static_cast<float>((2.0 * A * ((A - 1.0) - (A + 1.0) * cosw)) / a0);
    b2 = static_cast<float>((A * ((A + 1.0) - (A - 1.0) * cosw - two_sqrtA_alpha)) / a0);
    a1 = static_cast<float>((-2.0 * ((A - 1.0) + (A + 1.0) * cosw)) / a0);
    a2 = static_cast<float>(((A + 1.0) + (A - 1.0) * cosw - two_sqrtA_alpha) / a0);
}

void DspRack::Biquad::set_highshelf(double fs, double fc, double gain_db) {
    double A = std::pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * kPi * std::clamp(fc, 20.0, fs * 0.45) / fs;
    double cosw = std::cos(w0);
    double sinw = std::sin(w0);
    double alpha = sinw * 0.5 * std::sqrt(2.0);
    double two_sqrtA_alpha = 2.0 * std::sqrt(A) * alpha;
    double a0 = (A + 1.0) - (A - 1.0) * cosw + two_sqrtA_alpha;
    b0 = static_cast<float>((A * ((A + 1.0) + (A - 1.0) * cosw + two_sqrtA_alpha)) / a0);
    b1 = static_cast<float>((-2.0 * A * ((A - 1.0) + (A + 1.0) * cosw)) / a0);
    b2 = static_cast<float>((A * ((A + 1.0) + (A - 1.0) * cosw - two_sqrtA_alpha)) / a0);
    a1 = static_cast<float>((2.0 * ((A - 1.0) - (A + 1.0) * cosw)) / a0);
    a2 = static_cast<float>(((A + 1.0) - (A - 1.0) * cosw - two_sqrtA_alpha) / a0);
}

void DspRack::Biquad::set_bandpass(double fs, double fc, double q) {
    double w0 = 2.0 * kPi * std::clamp(fc, 20.0, fs * 0.45) / fs;
    double alpha = std::sin(w0) / (2.0 * std::max(q, 0.25));
    double a0 = 1.0 + alpha;
    b0 = static_cast<float>(alpha / a0);
    b1 = 0.0f;
    b2 = static_cast<float>(-alpha / a0);
    a1 = static_cast<float>((-2.0 * std::cos(w0)) / a0);
    a2 = static_cast<float>((1.0 - alpha) / a0);
}

void DspRack::CombFilter::init(size_t len) {
    buf.assign(std::max<size_t>(len, 16), 0.0f);
    idx = 0;
    store = 0.0f;
}

void DspRack::CombFilter::clear() {
    std::fill(buf.begin(), buf.end(), 0.0f);
    idx = 0;
    store = 0.0f;
}

void DspRack::AllpassFilter::init(size_t len) {
    buf.assign(std::max<size_t>(len, 16), 0.0f);
    idx = 0;
}

void DspRack::AllpassFilter::clear() {
    std::fill(buf.begin(), buf.end(), 0.0f);
    idx = 0;
}

void DspRack::prepare(double sample_rate, size_t max_block_size) {
    sample_rate_ = std::max(sample_rate, 8000.0);
    max_block_size_ = std::max<size_t>(max_block_size, 256);

    hpf_.reset();
    eq_warmth_.reset();
    eq_nasal_.reset();
    eq_presence_.reset();
    eq_air_.reset();
    deess_bp_.reset();
    deess_cut_.reset();
    air_noise_hp_.reset();

    gate_env_ = 0.0f;
    gate_gain_ = 1.0f;
    gate_hold_samples_ = 0;
    deess_env_ = 0.0f;
    speech_env_ = 0.0f;
    comp_env_ = 0.0f;
    tremor_phase_ = 0.0;
    robot_phase_ = 0.0;

    // Scale Freeverb-inspired delay lengths cleanly to sample rate
    double scale = sample_rate_ / 44100.0;
    const size_t comb_lens[4] = {1116, 1188, 1277, 1356};
    const size_t ap_lens[2] = {556, 441};
    for (size_t i = 0; i < 4; ++i) {
        combs_[i].init(static_cast<size_t>(comb_lens[i] * scale));
    }
    for (size_t i = 0; i < 2; ++i) {
        allpasses_[i].init(static_cast<size_t>(ap_lens[i] * scale));
    }

    scratch_dry_.assign(max_block_size_, 0.0f);
    scratch_rb_in_.assign(max_block_size_, 0.0f);
    scratch_rb_out_.assign(max_block_size_, 0.0f);

    using RB = RubberBand::RubberBandStretcher;
    live_shifter_ = std::make_unique<RB>(
        static_cast<size_t>(sample_rate_),
        1,
        RB::OptionProcessRealTime | RB::OptionPitchHighQuality | RB::OptionFormantPreserved | RB::OptionEngineFiner
    );
    live_shifter_->setMaxProcessSize(max_block_size_);

    update_filter_coefficients();
}

void DspRack::set_params(const RackParams& params) {
    target_params_ = params;
}

void DspRack::update_filter_coefficients() {
    hpf_.set_highpass(sample_rate_, active_params_.high_pass_hz, 0.707);
    eq_warmth_.set_peaking(sample_rate_, 140.0, 0.85, active_params_.warmth_db);
    eq_nasal_.set_peaking(sample_rate_, 380.0, 1.6, active_params_.nasal_control_db);
    eq_presence_.set_peaking(sample_rate_, 3000.0, 1.0, active_params_.presence_db);
    double air_gain = (active_params_.breathiness_pct / 100.0) * 4.0;
    eq_air_.set_highshelf(sample_rate_, 9500.0, air_gain);
    deess_bp_.set_bandpass(sample_rate_, 6800.0, 1.4);
    air_noise_hp_.set_highpass(sample_rate_, 5500.0, 0.707);
}

void DspRack::process_pre_vc(float* buffer, size_t num_samples) {
    if (!buffer || num_samples == 0) {
        return;
    }

    // Smoothly approach gate & HPF parameters
    active_params_.high_pass_hz += 0.25f * (target_params_.high_pass_hz - active_params_.high_pass_hz);
    active_params_.noise_gate_db += 0.25f * (target_params_.noise_gate_db - active_params_.noise_gate_db);
    hpf_.set_highpass(sample_rate_, active_params_.high_pass_hz, 0.707);

    float open_thresh = db_to_lin(active_params_.noise_gate_db);
    float close_thresh = db_to_lin(active_params_.noise_gate_db - 4.0f);
    float env_coef = std::exp(-1.0f / static_cast<float>(0.008 * sample_rate_));
    float attack_coef = 1.0f - std::exp(-1.0f / static_cast<float>(0.003 * sample_rate_));
    float release_coef = 1.0f - std::exp(-1.0f / static_cast<float>(0.080 * sample_rate_));
    int hold_len = static_cast<int>(0.045 * sample_rate_);

    for (size_t i = 0; i < num_samples; ++i) {
        float x = sanitize(buffer[i]);
        x = hpf_.process(x);

        float abs_x = std::abs(x);
        gate_env_ = env_coef * gate_env_ + (1.0f - env_coef) * abs_x;

        float target_g = gate_gain_;
        if (gate_env_ >= open_thresh) {
            target_g = 1.0f;
            gate_hold_samples_ = hold_len;
        } else if (gate_hold_samples_ > 0) {
            --gate_hold_samples_;
            target_g = 1.0f;
        } else if (gate_env_ < close_thresh) {
            target_g = 0.03f; // -30 dB gentle floor instead of hard mute
        }

        float coef = (target_g > gate_gain_) ? attack_coef : release_coef;
        gate_gain_ += coef * (target_g - gate_gain_);
        buffer[i] = sanitize(x * gate_gain_);
    }
}

void DspRack::process_post_vc(float* buffer, size_t num_samples) {
    if (!buffer || num_samples == 0) {
        return;
    }

    if (num_samples > scratch_dry_.size()) {
        // Fallback safe chunked processing if caller exceeds prepared block size
        size_t offset = 0;
        while (offset < num_samples) {
            size_t chunk = std::min(max_block_size_, num_samples - offset);
            process_post_vc(buffer + offset, chunk);
            offset += chunk;
        }
        return;
    }

    std::copy_n(buffer, num_samples, scratch_dry_.data());

    // Parameter smoothing per block
    auto smooth = [](float& cur, float tgt) { cur += 0.35f * (tgt - cur); };
    smooth(active_params_.fine_pitch_st, target_params_.fine_pitch_st);
    smooth(active_params_.fine_formant_st, target_params_.fine_formant_st);
    smooth(active_params_.speed_rate, target_params_.speed_rate);
    smooth(active_params_.tremor_pct, target_params_.tremor_pct);
    smooth(active_params_.warmth_db, target_params_.warmth_db);
    smooth(active_params_.nasal_control_db, target_params_.nasal_control_db);
    smooth(active_params_.presence_db, target_params_.presence_db);
    smooth(active_params_.de_esser_pct, target_params_.de_esser_pct);
    smooth(active_params_.breathiness_pct, target_params_.breathiness_pct);
    smooth(active_params_.grit_pct, target_params_.grit_pct);
    smooth(active_params_.robot_pct, target_params_.robot_pct);
    smooth(active_params_.reverb_pct, target_params_.reverb_pct);
    smooth(active_params_.compression_pct, target_params_.compression_pct);
    active_params_.bypass = target_params_.bypass;

    update_filter_coefficients();

    // Optional real-time micro-pitch/formant nudge via Rubber Band (bypassed cleanly at 0 st)
    if (live_shifter_ && (std::abs(active_params_.fine_pitch_st) > 0.04f || std::abs(active_params_.fine_formant_st) > 0.04f)) {
        double pitch_scale = std::pow(2.0, static_cast<double>(active_params_.fine_pitch_st) / 12.0);
        double formant_scale = std::pow(2.0, static_cast<double>(active_params_.fine_formant_st) / 12.0);
        live_shifter_->setPitchScale(pitch_scale);
        live_shifter_->setFormantScale(formant_scale);
        std::copy_n(buffer, num_samples, scratch_rb_in_.data());
        const float* in_ptr = scratch_rb_in_.data();
        live_shifter_->process(&in_ptr, num_samples, false);
        int avail = live_shifter_->available();
        if (avail >= static_cast<int>(num_samples)) {
            float* out_ptr = scratch_rb_out_.data();
            live_shifter_->retrieve(&out_ptr, num_samples);
            std::copy_n(scratch_rb_out_.data(), num_samples, buffer);
        }
    }

    float deess_amt = std::clamp(active_params_.de_esser_pct / 100.0f, 0.0f, 1.0f);
    float deess_thresh = 0.06f - 0.04f * deess_amt;
    float deess_att = 1.0f - std::exp(-1.0f / static_cast<float>(0.0015 * sample_rate_));
    float deess_rel = 1.0f - std::exp(-1.0f / static_cast<float>(0.035 * sample_rate_));

    float breath_amt = std::clamp(active_params_.breathiness_pct / 100.0f, 0.0f, 1.0f);
    float grit_amt = std::clamp(active_params_.grit_pct / 100.0f, 0.0f, 1.0f);
    float tremor_amt = std::clamp(active_params_.tremor_pct / 100.0f, 0.0f, 1.0f);
    float robot_amt = std::clamp(active_params_.robot_pct / 100.0f, 0.0f, 1.0f);
    float reverb_amt = std::clamp(active_params_.reverb_pct / 100.0f, 0.0f, 1.0f) * 0.45f;
    float comp_amt = std::clamp(active_params_.compression_pct / 100.0f, 0.0f, 1.0f);

    float comp_thresh = db_to_lin(-12.0f - 14.0f * comp_amt);
    float comp_ratio = 1.0f + 3.5f * comp_amt;
    float comp_makeup = db_to_lin(3.5f * comp_amt);
    float comp_att = 1.0f - std::exp(-1.0f / static_cast<float>(0.008 * sample_rate_));
    float comp_rel = 1.0f - std::exp(-1.0f / static_cast<float>(0.110 * sample_rate_));

    double tremor_inc = 2.0 * kPi * 5.5 / sample_rate_;
    double robot_inc = 2.0 * kPi * 115.0 / sample_rate_;
    float target_bypass = active_params_.bypass ? 1.0f : 0.0f;

    for (size_t i = 0; i < num_samples; ++i) {
        float x = sanitize(buffer[i]);

        // 1. Hindi & Hinglish Tone EQ
        x = eq_warmth_.process(x);
        x = eq_nasal_.process(x);
        x = eq_presence_.process(x);
        x = eq_air_.process(x);

        // 2. Dynamic Sibilance De-Esser (श/स/s/sh band)
        if (deess_amt > 0.01f) {
            float sib = deess_bp_.process(x);
            float abs_sib = std::abs(sib);
            float coef = (abs_sib > deess_env_) ? deess_att : deess_rel;
            deess_env_ += coef * (abs_sib - deess_env_);
            if (deess_env_ > deess_thresh) {
                float over = deess_env_ - deess_thresh;
                float reduce = std::clamp((over / (deess_env_ + 1e-6f)) * deess_amt * 1.35f, 0.0f, 0.72f);
                x -= sib * reduce;
            }
        }

        // 3. Natural Breathiness / Air (voiced-envelope filtered high-band air)
        speech_env_ = 0.995f * speech_env_ + 0.005f * std::abs(x);
        if (breath_amt > 0.01f) {
            noise_seed_ = noise_seed_ * 1664525u + 1013904223u;
            float white = (static_cast<float>(noise_seed_ >> 9) / 4194304.0f) - 1.0f;
            float air = air_noise_hp_.process(white);
            x += air * speech_env_ * (breath_amt * 0.22f);
        }

        // 4. Gentle Tube Warmth / Grit
        if (grit_amt > 0.01f) {
            float driven = std::tanh(x * (1.0f + 2.8f * grit_amt)) * 0.85f;
            x = x * (1.0f - grit_amt * 0.45f) + driven * (grit_amt * 0.45f);
        }

        // 5. Optional Vocal Tremor
        if (tremor_amt > 0.01f) {
            float lfo = 1.0f - tremor_amt * 0.30f * (0.5f + 0.5f * static_cast<float>(std::sin(tremor_phase_)));
            x *= lfo;
            tremor_phase_ += tremor_inc;
            if (tremor_phase_ > 2.0 * kPi) tremor_phase_ -= 2.0 * kPi;
        }

        // 6. Optional Creative Robot Modulation (off by default at 0%)
        if (robot_amt > 0.01f) {
            float mod = static_cast<float>(std::sin(robot_phase_));
            x = x * (1.0f - robot_amt) + (x * mod) * robot_amt;
            robot_phase_ += robot_inc;
            if (robot_phase_ > 2.0 * kPi) robot_phase_ -= 2.0 * kPi;
        }

        // 7. Broadcast Compressor + Soft Safety Ceiling Limiter
        if (comp_amt > 0.01f) {
            float abs_x = std::abs(x);
            float coef = (abs_x > comp_env_) ? comp_att : comp_rel;
            comp_env_ += coef * (abs_x - comp_env_);
            float gain = 1.0f;
            if (comp_env_ > comp_thresh) {
                float over_ratio = comp_env_ / comp_thresh;
                float target_out = std::pow(over_ratio, 1.0f / comp_ratio) * comp_thresh;
                gain = target_out / (comp_env_ + 1e-6f);
            }
            x *= gain * comp_makeup;
        }

        // 8. Studio Room Reverb
        if (reverb_amt > 0.005f) {
            float rev_in = x * 0.25f;
            float acc = 0.0f;
            for (auto& c : combs_) {
                acc += c.process(rev_in);
            }
            for (auto& ap : allpasses_) {
                acc = ap.process(acc);
            }
            x = x * (1.0f - reverb_amt * 0.35f) + acc * reverb_amt;
        }

        // Soft limiter prevents digital clipping
        x = std::tanh(x * 0.98f);

        // Smooth A/B bypass crossfade
        bypass_mix_ += 0.005f * (target_bypass - bypass_mix_);
        float dry = sanitize(scratch_dry_[i]);
        buffer[i] = sanitize(x * (1.0f - bypass_mix_) + dry * bypass_mix_);
    }
}

void DspRack::process_full(float* buffer, size_t num_samples) {
    process_pre_vc(buffer, num_samples);
    process_post_vc(buffer, num_samples);
}

} // namespace voicer
