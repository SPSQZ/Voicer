#pragma once

#include <string>
#include <vector>

namespace voicer {

struct InputProfile {
    double sample_rate = 24000.0;
    double duration_s = 0.0;
    double median_f0_hz = 0.0;
    double f0_p10_hz = 0.0;
    double f0_p90_hz = 0.0;
    double f0_spread_st = 0.0;
    double speech_rms_db = -60.0;
    double noise_floor_db = -72.0;
    double warmth_ratio_db = 0.0;     // 80–240 Hz vs mid reference
    double nasal_ratio_db = 0.0;      // 280–480 Hz vs mid reference
    double presence_ratio_db = 0.0;   // 2000–4500 Hz vs mid reference
    double sibilance_ratio_db = 0.0;  // 5500–8500 Hz vs mid reference
    double speaking_rate_sps = 0.0;   // estimated syllables per second
    double voiced_fraction = 0.0;
    std::string voice_class = "Unvoiced";
};

class InputAnalyzer {
public:
    InputProfile analyze(const float* samples, size_t num_samples, double sample_rate) const;
    InputProfile analyze(const std::vector<float>& samples, double sample_rate) const;
};

} // namespace voicer
