#include "calibration.hpp"

#include <algorithm>
#include <cmath>

namespace voicer {

namespace {

float clampf(double v, double lo, double hi) {
    return static_cast<float>(std::clamp(v, lo, hi));
}

} // namespace

CalibrationResult CalibrationEngine::calibrate(const InputProfile& input, const TargetVoiceProfile& target) const {
    CalibrationResult out;
    RackParams& p = out.params;

    // 1. Pre-VC cleanup adapted to measured noise floor and low-end rumble
    p.high_pass_hz = (input.warmth_ratio_db > 4.0) ? 95.0f : 80.0f;
    p.noise_gate_db = clampf(input.noise_floor_db + 6.0, -68.0, -34.0);

    // 2. Neural VC pitch & cadence alignment from input F0 vs target F0
    double in_f0 = (input.median_f0_hz > 50.0) ? input.median_f0_hz : 135.0;
    double tgt_f0 = (target.median_f0_hz > 50.0) ? target.median_f0_hz : 210.0;
    double gap_st = 12.0 * std::log2(tgt_f0 / in_f0);
    out.computed_f0_gap_st = gap_st;

    // Auto-F0 adjust handles baseline speaker matching; residual shift keeps wide cross-gender/child jumps natural.
    p.vc_auto_f0_adjust = std::abs(gap_st) >= 1.5;
    p.vc_semi_tone_shift = clampf(gap_st, -12.0, 14.0);

    if (target.category == "child") {
        // Adult speakers naturally articulate slower than children; nudge cadence slightly faster.
        p.vc_length_adjust = (input.speaking_rate_sps > 0.5 && input.speaking_rate_sps < 4.5) ? 0.92f : 0.95f;
    } else {
        p.vc_length_adjust = 1.0f;
    }

    // 3. Keep live DSP micro-pitch/formant neutral so neural VC carries identity cleanly
    p.fine_pitch_st = 0.0f;
    p.fine_formant_st = 0.0f;
    p.speed_rate = 1.0f;
    p.tremor_pct = 0.0f;

    // 4. Input-aware Hindi & Hinglish tone calibration
    double desired_warmth = target.target_warmth_db;
    if (target.category == "male" && target.median_f0_hz < 145.0) {
        desired_warmth = std::max(desired_warmth, 2.5);
    } else if (target.category == "child") {
        desired_warmth = -1.0;
    }
    p.warmth_db = clampf(desired_warmth - 0.35 * input.warmth_ratio_db, -4.0, 5.5);

    // Tame boxy/nasal energy (~380 Hz) automatically if input is nasal-heavy
    double nasal_excess = std::max(0.0, input.nasal_ratio_db + 2.0);
    p.nasal_control_db = clampf(-0.45 * nasal_excess, -5.0, 2.0);

    double desired_presence = target.target_presence_db;
    if (target.category == "child") {
        desired_presence = 2.5;
    }
    p.presence_db = clampf(desired_presence - 0.25 * input.presence_ratio_db, -3.0, 5.0);

    // Scale Hindi/English sibilance de-esser based on measured 5.5-8.5 kHz ratio
    p.de_esser_pct = clampf(26.0 + (input.sibilance_ratio_db + 16.0) * 2.4, 10.0, 75.0);

    // 5. Natural texture defaults (synthetic robot effect strictly disabled)
    p.breathiness_pct = (target.category == "female") ? 6.0f : 0.0f;
    p.grit_pct = (target.category == "male" && target.median_f0_hz < 130.0) ? 3.0f : 0.0f;
    p.robot_pct = 0.0f;
    p.reverb_pct = 6.0f;
    p.compression_pct = 35.0f;
    p.bypass = false;

    return out;
}

} // namespace voicer
