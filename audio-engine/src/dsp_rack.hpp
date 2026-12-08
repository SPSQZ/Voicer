#pragma once

#include "calibration.hpp"
#include "rubberband/RubberBandStretcher.h"

#include <array>
#include <cstdint>
#include <memory>
#include <vector>

namespace voicer {

class DspRack {
public:
    DspRack() = default;

    void prepare(double sample_rate, size_t max_block_size);
    void set_params(const RackParams& params);
    const RackParams& params() const { return target_params_; }

    // Pre-VC cleanup (80 Hz HPF + adaptive smooth Noise Gate)
    void process_pre_vc(float* buffer, size_t num_samples);

    // Post-VC Live Studio Rack (Tone EQ, De-Esser, Texture, Compressor/Limiter, Reverb, Bypass)
    void process_post_vc(float* buffer, size_t num_samples);

    // Full end-to-end helper for dry-bypass testing or non-VC auditioning
    void process_full(float* buffer, size_t num_samples);

private:
    struct Biquad {
        float b0 = 1.0f, b1 = 0.0f, b2 = 0.0f, a1 = 0.0f, a2 = 0.0f;
        float z1 = 0.0f, z2 = 0.0f;

        void reset() { z1 = 0.0f; z2 = 0.0f; }
        void set_highpass(double fs, double fc, double q);
        void set_peaking(double fs, double fc, double q, double gain_db);
        void set_lowshelf(double fs, double fc, double gain_db);
        void set_highshelf(double fs, double fc, double gain_db);
        void set_bandpass(double fs, double fc, double q);

        inline float process(float x) {
            float y = b0 * x + z1;
            z1 = b1 * x - a1 * y + z2;
            z2 = b2 * x - a2 * y;
            return y;
        }
    };

    struct CombFilter {
        std::vector<float> buf;
        size_t idx = 0;
        float store = 0.0f;
        float damp = 0.35f;
        float feedback = 0.78f;

        void init(size_t len);
        void clear();
        inline float process(float in) {
            float out = buf[idx];
            store = out * (1.0f - damp) + store * damp;
            buf[idx] = in + store * feedback;
            idx = (idx + 1) % buf.size();
            return out;
        }
    };

    struct AllpassFilter {
        std::vector<float> buf;
        size_t idx = 0;
        float feedback = 0.5f;

        void init(size_t len);
        void clear();
        inline float process(float in) {
            float buf_out = buf[idx];
            float out = -in + buf_out;
            buf[idx] = in + buf_out * feedback;
            idx = (idx + 1) % buf.size();
            return out;
        }
    };

    void update_filter_coefficients();

    double sample_rate_ = 48000.0;
    size_t max_block_size_ = 2048;

    RackParams target_params_{};
    RackParams active_params_{};

    // Pre-VC cleanup state
    Biquad hpf_;
    float gate_env_ = 0.0f;
    float gate_gain_ = 1.0f;
    int gate_hold_samples_ = 0;

    // Post-VC Tone & De-esser
    Biquad eq_warmth_;
    Biquad eq_nasal_;
    Biquad eq_presence_;
    Biquad eq_air_;
    Biquad deess_bp_;
    Biquad deess_cut_;
    float deess_env_ = 0.0f;

    // Breathiness air generator state
    uint32_t noise_seed_ = 0x12345678u;
    Biquad air_noise_hp_;
    float speech_env_ = 0.0f;

    // Tremor & Robot oscillators
    double tremor_phase_ = 0.0;
    double robot_phase_ = 0.0;

    // Compressor envelope
    float comp_env_ = 0.0f;

    // Reverb filters
    std::array<CombFilter, 4> combs_{};
    std::array<AllpassFilter, 2> allpasses_{};

    // Optional live micro-pitch / formant shifter (pre-allocated)
    std::unique_ptr<RubberBand::RubberBandStretcher> live_shifter_;
    std::vector<float> scratch_dry_;
    std::vector<float> scratch_rb_in_;
    std::vector<float> scratch_rb_out_;

    float bypass_mix_ = 0.0f; // 0 = processed, 1 = bypassed
};

} // namespace voicer
