#pragma once

#include "input_analyzer.hpp"
#include <string>

namespace voicer {

struct TargetVoiceProfile {
    std::string id = "female_hindi_clean";
    std::string category = "female"; // "male" | "female" | "child"
    double median_f0_hz = 220.0;
    double target_warmth_db = 1.5;
    double target_presence_db = 1.5;
};

struct RackParams {
    // Pre-VC cleanup
    float high_pass_hz = 80.0f;
    float noise_gate_db = -56.0f;

    // Neural VC guidance (sent to GPU worker)
    bool vc_auto_f0_adjust = true;
    float vc_semi_tone_shift = 0.0f;
    float vc_length_adjust = 1.0f;

    // Post-VC live micro-identity
    float fine_pitch_st = 0.0f;
    float fine_formant_st = 0.0f;
    float speed_rate = 1.0f;
    float tremor_pct = 0.0f;

    // Hindi & Hinglish Tone
    float warmth_db = 0.0f;
    float nasal_control_db = 0.0f;
    float presence_db = 0.0f;
    float de_esser_pct = 28.0f;

    // Character FX & Dynamics (robot strictly off by default)
    float breathiness_pct = 0.0f;
    float grit_pct = 0.0f;
    float robot_pct = 0.0f;
    float reverb_pct = 6.0f;
    float compression_pct = 35.0f;

    bool bypass = false;
};

struct CalibrationResult {
    double computed_f0_gap_st = 0.0;
    RackParams params;
};

class CalibrationEngine {
public:
    CalibrationResult calibrate(const InputProfile& input, const TargetVoiceProfile& target) const;
};

} // namespace voicer
