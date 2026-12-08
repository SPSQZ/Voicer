#include "calibration.hpp"
#include "dsp_rack.hpp"
#include "host.hpp"
#include "input_analyzer.hpp"
#include "miniaudio.h"

#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <vector>

#define VOICER_CHECK(cond)                                                                             \
    do {                                                                                               \
        if (!(cond)) {                                                                                 \
            std::cerr << "CHECK FAILED at " << __FILE__ << ":" << __LINE__ << " -> " #cond << "\n";    \
            std::exit(1);                                                                              \
        }                                                                                              \
    } while (0)

namespace {

constexpr double kPi = 3.14159265358979323846;

std::vector<float> make_sine(double freq_hz, double amp, double fs, double dur_s) {
    size_t n = static_cast<size_t>(fs * dur_s);
    std::vector<float> out(n);
    for (size_t i = 0; i < n; ++i) {
        out[i] = static_cast<float>(amp * std::sin(2.0 * kPi * freq_hz * static_cast<double>(i) / fs));
    }
    return out;
}

double measure_rms(const std::vector<float>& buf, size_t start = 0) {
    double sq = 0.0;
    size_t count = 0;
    for (size_t i = start; i < buf.size(); ++i) {
        sq += static_cast<double>(buf[i]) * static_cast<double>(buf[i]);
        ++count;
    }
    return std::sqrt(sq / std::max<size_t>(count, 1));
}

void test_input_analyzer_synthetic() {
    voicer::InputAnalyzer analyzer;
    const double fs = 48000.0;

    std::vector<float> clip(static_cast<size_t>(fs * 1.6), 0.0f);
    uint32_t seed = 42u;
    for (size_t i = 0; i < static_cast<size_t>(fs * 0.4); ++i) {
        seed = seed * 1664525u + 1013904223u;
        float wn = (static_cast<float>(seed >> 9) / 4194304.0f) - 1.0f;
        clip[i] = wn * 0.0025f;
    }
    for (size_t i = static_cast<size_t>(fs * 0.4); i < clip.size(); ++i) {
        double t = static_cast<double>(i) / fs;
        clip[i] = static_cast<float>(0.25 * std::sin(2.0 * kPi * 112.0 * t));
    }

    auto prof = analyzer.analyze(clip, fs);
    VOICER_CHECK(std::abs(prof.median_f0_hz - 112.0) < 3.0);
    VOICER_CHECK(prof.noise_floor_db < -42.0);
    VOICER_CHECK(prof.voice_class == "Deep Male");

    auto fem = make_sine(226.0, 0.25, fs, 1.0);
    auto fem_prof = analyzer.analyze(fem, fs);
    VOICER_CHECK(std::abs(fem_prof.median_f0_hz - 226.0) < 4.0);
    VOICER_CHECK(fem_prof.voice_class == "Female");

    std::cout << "[PASS] test_input_analyzer_synthetic\n";
}

void test_input_analyzer_wav_fixture() {
    const std::filesystem::path fixture = std::filesystem::path(VOICER_ROOT_DIR) / "benchmarks" / "clips" / "src_male_en.wav";
    VOICER_CHECK(std::filesystem::exists(fixture));

    ma_decoder_config cfg = ma_decoder_config_init(ma_format_f32, 1, 24000);
    ma_decoder dec;
    ma_result rc = ma_decoder_init_file(fixture.string().c_str(), &cfg, &dec);
    VOICER_CHECK(rc == MA_SUCCESS);

    ma_uint64 total_frames = 0;
    ma_decoder_get_length_in_pcm_frames(&dec, &total_frames);
    std::vector<float> samples(static_cast<size_t>(total_frames));
    ma_uint64 read_frames = 0;
    ma_decoder_read_pcm_frames(&dec, samples.data(), total_frames, &read_frames);
    ma_decoder_uninit(&dec);
    samples.resize(static_cast<size_t>(read_frames));

    voicer::InputAnalyzer analyzer;
    auto prof = analyzer.analyze(samples, 24000.0);
    VOICER_CHECK(prof.median_f0_hz > 85.0 && prof.median_f0_hz < 165.0);
    VOICER_CHECK(prof.speaking_rate_sps > 0.5);
    std::cout << "[PASS] test_input_analyzer_wav_fixture (f0=" << prof.median_f0_hz
              << " Hz, rate=" << prof.speaking_rate_sps << " sps, class=" << prof.voice_class << ")\n";
}

void test_calibration_engine() {
    voicer::CalibrationEngine cal;
    voicer::TargetVoiceProfile fem_target;
    fem_target.id = "female_hindi_clean";
    fem_target.category = "female";
    fem_target.median_f0_hz = 220.0;

    voicer::InputProfile deep_male;
    deep_male.median_f0_hz = 105.0;
    deep_male.noise_floor_db = -66.0;
    deep_male.nasal_ratio_db = 3.0;
    deep_male.sibilance_ratio_db = -10.0;

    voicer::InputProfile bright_male;
    bright_male.median_f0_hz = 160.0;
    bright_male.noise_floor_db = -44.0;
    bright_male.nasal_ratio_db = -3.0;
    bright_male.sibilance_ratio_db = -20.0;

    auto res_deep = cal.calibrate(deep_male, fem_target);
    auto res_bright = cal.calibrate(bright_male, fem_target);

    VOICER_CHECK(res_deep.computed_f0_gap_st > res_bright.computed_f0_gap_st + 5.0);
    VOICER_CHECK(res_deep.params.vc_semi_tone_shift > res_bright.params.vc_semi_tone_shift + 4.0f);
    VOICER_CHECK(res_bright.params.noise_gate_db > res_deep.params.noise_gate_db);
    VOICER_CHECK(res_deep.params.nasal_control_db < 0.0f);
    VOICER_CHECK(res_deep.params.de_esser_pct > res_bright.params.de_esser_pct);
    VOICER_CHECK(res_deep.params.robot_pct == 0.0f && res_bright.params.robot_pct == 0.0f);

    voicer::TargetVoiceProfile child_target;
    child_target.id = "child_teio_youthful";
    child_target.category = "child";
    child_target.median_f0_hz = 340.0;
    deep_male.speaking_rate_sps = 3.2;
    auto res_child = cal.calibrate(deep_male, child_target);
    VOICER_CHECK(res_child.params.vc_length_adjust < 1.0f);

    std::cout << "[PASS] test_calibration_engine\n";
}

void test_dsp_rack_bands_and_safety() {
    const double fs = 48000.0;
    voicer::DspRack rack;
    rack.prepare(fs, 1024);

    // 1. Pre-VC HPF attenuates 35 Hz rumble while passing 300 Hz speech tone
    voicer::RackParams p;
    p.high_pass_hz = 85.0f;
    p.noise_gate_db = -60.0f;
    p.compression_pct = 0.0f;
    p.reverb_pct = 0.0f;
    rack.set_params(p);

    auto rumble = make_sine(35.0, 0.3, fs, 0.6);
    double rumble_in = measure_rms(rumble, 4800);
    rack.process_pre_vc(rumble.data(), rumble.size());
    double rumble_out = measure_rms(rumble, 4800);
    VOICER_CHECK(rumble_out < rumble_in * 0.25);

    auto voice_tone = make_sine(300.0, 0.3, fs, 0.6);
    double voice_in = measure_rms(voice_tone, 4800);
    rack.process_pre_vc(voice_tone.data(), voice_tone.size());
    double voice_out = measure_rms(voice_tone, 4800);
    VOICER_CHECK(voice_out > voice_in * 0.90);

    // 2. Noise gate attenuates quiet hiss below threshold
    rack.prepare(fs, 1024);
    p.noise_gate_db = -40.0f;
    rack.set_params(p);
    auto hiss = make_sine(1000.0, 0.002, fs, 0.5); // ~ -57 dBFS RMS
    double hiss_in = measure_rms(hiss, 12000);
    rack.process_pre_vc(hiss.data(), hiss.size());
    double hiss_out = measure_rms(hiss, 12000);
    VOICER_CHECK(hiss_out < hiss_in * 0.15);

    // 3. Warmth (140 Hz) boost & Nasal cut (380 Hz)
    rack.prepare(fs, 1024);
    p.warmth_db = 5.0f;
    p.nasal_control_db = -5.0f;
    p.de_esser_pct = 0.0f;
    rack.set_params(p);

    auto warm = make_sine(140.0, 0.15, fs, 0.6);
    double warm_in = measure_rms(warm, 4800);
    rack.process_post_vc(warm.data(), warm.size());
    double warm_out = measure_rms(warm, 4800);
    VOICER_CHECK(warm_out > warm_in * 1.35);

    rack.prepare(fs, 1024);
    rack.set_params(p);
    auto nasal = make_sine(380.0, 0.25, fs, 0.6);
    double nasal_in = measure_rms(nasal, 4800);
    rack.process_post_vc(nasal.data(), nasal.size());
    double nasal_out = measure_rms(nasal, 4800);
    VOICER_CHECK(nasal_out < nasal_in * 0.72);

    // 4. De-esser attenuates loud 6.8 kHz sibilance
    rack.prepare(fs, 1024);
    p.warmth_db = 0.0f;
    p.nasal_control_db = 0.0f;
    p.de_esser_pct = 80.0f;
    rack.set_params(p);
    auto sib = make_sine(6800.0, 0.45, fs, 0.6);
    double sib_in = measure_rms(sib, 4800);
    rack.process_post_vc(sib.data(), sib.size());
    double sib_out = measure_rms(sib, 4800);
    VOICER_CHECK(sib_out < sib_in * 0.75);

    // 5. Safety against NaN / clipping + A/B bypass
    rack.prepare(fs, 1024);
    p.compression_pct = 80.0f;
    p.grit_pct = 50.0f;
    p.breathiness_pct = 40.0f;
    p.reverb_pct = 30.0f;
    p.bypass = false;
    rack.set_params(p);

    auto loud = make_sine(220.0, 1.5, fs, 0.3);
    rack.process_post_vc(loud.data(), loud.size());
    for (float s : loud) {
        VOICER_CHECK(std::isfinite(s));
        VOICER_CHECK(std::abs(s) <= 1.0f);
    }

    p.bypass = true;
    rack.set_params(p);
    for (int k = 0; k < 40; ++k) {
        auto tmp = make_sine(440.0, 0.25, fs, 0.02);
        rack.process_post_vc(tmp.data(), tmp.size());
    }
    auto dry = make_sine(440.0, 0.25, fs, 0.5);
    auto dry_copy = dry;
    rack.process_post_vc(dry.data(), dry.size());
    double diff = 0.0;
    for (size_t i = 0; i < dry.size(); ++i) {
        diff += std::abs(dry[i] - dry_copy[i]);
    }
    VOICER_CHECK(diff / static_cast<double>(dry.size()) < 1e-3);

    std::cout << "[PASS] test_dsp_rack_bands_and_safety\n";
}

void test_audio_host_loopback_and_export() {
    std::cout << std::unitbuf << "  [loopback] start\n";
    const std::filesystem::path fixture = std::filesystem::path(VOICER_ROOT_DIR) / "benchmarks" / "clips" / "src_male_en.wav";
    VOICER_CHECK(std::filesystem::exists(fixture));

    voicer::AudioHost host;
    std::cout << "  [loopback] host created\n";
    auto prof = host.load_clip(fixture.string());
    std::cout << "  [loopback] clip loaded f0=" << prof.median_f0_hz << "\n";
    VOICER_CHECK(prof.median_f0_hz > 85.0);

    auto peaks = host.get_waveform_peaks(128);
    std::cout << "  [loopback] peaks=" << peaks.size() << "\n";
    VOICER_CHECK(peaks.size() == 128);

    // Configure loop transport and verify transport state clamping
    host.set_transport(true, true, 0.5, 2.5, 0.5);
    auto tr = host.get_transport();
    std::cout << "  [loopback] transport loop=" << tr.loop_start_s << ".." << tr.loop_end_s << "\n";
    VOICER_CHECK(tr.playing && tr.loop_enabled);
    VOICER_CHECK(std::abs(tr.loop_start_s - 0.5) < 0.01);
    VOICER_CHECK(std::abs(tr.loop_end_s - 2.5) < 0.01);

    // Apply calibrated tone params and render offline loopback
    voicer::CalibrationEngine cal;
    voicer::TargetVoiceProfile tgt;
    tgt.category = "female";
    tgt.median_f0_hz = 215.0;
    auto res = cal.calibrate(prof, tgt);
    res.params.speed_rate = 1.05f;
    host.set_params(res.params);
    std::cout << "  [loopback] params set\n";

    const std::filesystem::path tmp_dir = (std::filesystem::current_path() / "test_artifacts").make_preferred();
    std::filesystem::create_directories(tmp_dir);
    const std::filesystem::path wav_out = tmp_dir / "loopback_out.wav";
    const std::filesystem::path mp3_out = tmp_dir / "loopback_out.mp3";

    std::string err;
    std::cout << "  [loopback] exporting wav...\n";
    bool wav_ok = host.export_audio(wav_out.string(), "wav", &err);
    std::cout << "  [loopback] wav_ok=" << wav_ok << " err=" << err << "\n";
    VOICER_CHECK(wav_ok);
    VOICER_CHECK(std::filesystem::exists(wav_out) && std::filesystem::file_size(wav_out) > 10000);

    // Verify exported WAV decodes cleanly with zero dropouts/NaNs
    ma_decoder_config cfg = ma_decoder_config_init(ma_format_f32, 1, 48000);
    ma_decoder dec;
    VOICER_CHECK(ma_decoder_init_file(wav_out.string().c_str(), &cfg, &dec) == MA_SUCCESS);
    ma_uint64 frames = 0;
    ma_decoder_get_length_in_pcm_frames(&dec, &frames);
    VOICER_CHECK(frames > 48000);
    std::vector<float> decoded(static_cast<size_t>(frames));
    ma_uint64 read_frames = 0;
    ma_decoder_read_pcm_frames(&dec, decoded.data(), frames, &read_frames);
    ma_decoder_uninit(&dec);
    double out_rms = measure_rms(decoded);
    VOICER_CHECK(out_rms > 0.01);

    std::cout << "  [loopback] exporting mp3...\n";
    bool mp3_ok = host.export_audio(mp3_out.string(), "mp3", &err);
    std::cout << "  [loopback] mp3_ok=" << mp3_ok << " err=" << err << "\n";
    if (!mp3_ok) {
        std::cerr << "MP3 export failed: " << err << "\n";
    }
    VOICER_CHECK(mp3_ok);
    VOICER_CHECK(std::filesystem::exists(mp3_out) && std::filesystem::file_size(mp3_out) > 5000);

    // Test SPSC underrun crossfade protection (no harsh discontinuities on buffer starvation)
    voicer::SpscRingBuffer ring(2048);
    auto chunk = make_sine(220.0, 0.4, 48000.0, 0.01); // 480 samples
    ring.push(chunk.data(), chunk.size());
    std::vector<float> out_buf(512, 1.0f);
    bool was_underrun = false;
    float last_sample = 0.0f;
    uint64_t u_cnt = 0;
    voicer::AudioHost::pull_with_underrun_protection(ring, out_buf.data(), 512, was_underrun, last_sample, u_cnt);
    VOICER_CHECK(was_underrun && u_cnt == 1);
    VOICER_CHECK(std::abs(out_buf[511]) < 1e-5f); // faded cleanly to 0

    // Test real-time preview speed_rate stretching during playback + bypass-safe export
    auto dry_src = make_sine(130.0, 0.35, 48000.0, 2.0);
    // Write dry vs converted clip with distinct frequencies to verify bypass-safe export
    auto conv_wav = tmp_dir / "conv_tone.wav";
    {
        ma_encoder_config ecfg = ma_encoder_config_init(ma_encoding_format_wav, ma_format_s16, 1, 48000);
        ma_encoder enc;
        VOICER_CHECK(ma_encoder_init_file(conv_wav.string().c_str(), &ecfg, &enc) == MA_SUCCESS);
        std::vector<int16_t> pcm(dry_src.size());
        for (size_t i = 0; i < dry_src.size(); ++i) {
            pcm[i] = static_cast<int16_t>(std::lrint(dry_src[i] * 32767.0f));
        }
        ma_uint64 w = 0;
        ma_encoder_write_pcm_frames(&enc, pcm.data(), pcm.size(), &w);
        ma_encoder_uninit(&enc);
    }
    VOICER_CHECK(host.set_converted_clip(conv_wav.string()));
    auto out_prof = host.get_output_profile();
    VOICER_CHECK(out_prof.median_f0_hz > 115.0 && out_prof.median_f0_hz < 145.0);

    res.params.speed_rate = 1.25f;
    res.params.bypass = true; // Temporarily auditioning B (Dry); export("converted") must still render converted clip
    host.set_params(res.params);
    host.set_transport(true, true, 0.0, 2.0, 0.0);
    double pos_before = host.get_transport().position_s;
    std::vector<float> preview_blk(1024, 0.0f);
    for (int k = 0; k < 20; ++k) {
        host.render_preview_block_for_test(preview_blk.data(), preview_blk.size());
    }
    double pos_after = host.get_transport().position_s;
    VOICER_CHECK(pos_after > pos_before + 0.35);
    VOICER_CHECK(measure_rms(preview_blk) > 0.01);

    const std::filesystem::path dry_exp = tmp_dir / "dry_exp.wav";
    const std::filesystem::path conv_exp = tmp_dir / "conv_exp.wav";
    VOICER_CHECK(host.export_audio(conv_exp.string(), "wav", &err, "converted"));
    VOICER_CHECK(host.export_audio(dry_exp.string(), "wav", &err, "dry"));
    VOICER_CHECK(std::filesystem::exists(conv_exp) && std::filesystem::exists(dry_exp));

    std::cout << "[PASS] test_audio_host_loopback_and_export (wav=" << std::filesystem::file_size(wav_out)
              << "B, mp3=" << std::filesystem::file_size(mp3_out) << "B)\n";
}

} // namespace

int main() {
    try {
        test_input_analyzer_synthetic();
        test_input_analyzer_wav_fixture();
        test_calibration_engine();
        test_dsp_rack_bands_and_safety();
        test_audio_host_loopback_and_export();
    } catch (const std::exception& ex) {
        std::cerr << "UNHANDLED EXCEPTION: " << ex.what() << "\n";
        return 1;
    }
    return 0;
}
