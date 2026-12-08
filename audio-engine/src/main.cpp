#include "calibration.hpp"
#include "host.hpp"
#include "nlohmann/json.hpp"

#include <iostream>
#include <string>

using json = nlohmann::json;

namespace {

json profile_to_json(const voicer::InputProfile& p) {
    return {
        {"sampleRate", p.sample_rate},
        {"durationS", p.duration_s},
        {"medianF0Hz", p.median_f0_hz},
        {"f0P10Hz", p.f0_p10_hz},
        {"f0P90Hz", p.f0_p90_hz},
        {"f0SpreadSt", p.f0_spread_st},
        {"speechRmsDb", p.speech_rms_db},
        {"noiseFloorDb", p.noise_floor_db},
        {"warmthRatioDb", p.warmth_ratio_db},
        {"nasalRatioDb", p.nasal_ratio_db},
        {"presenceRatioDb", p.presence_ratio_db},
        {"sibilanceRatioDb", p.sibilance_ratio_db},
        {"speakingRateSps", p.speaking_rate_sps},
        {"voicedFraction", p.voiced_fraction},
        {"voiceClass", p.voice_class},
    };
}

voicer::InputProfile json_to_profile(const json& j) {
    voicer::InputProfile p;
    p.sample_rate = j.value("sampleRate", 24000.0);
    p.duration_s = j.value("durationS", 0.0);
    p.median_f0_hz = j.value("medianF0Hz", 135.0);
    p.f0_p10_hz = j.value("f0P10Hz", 110.0);
    p.f0_p90_hz = j.value("f0P90Hz", 170.0);
    p.f0_spread_st = j.value("f0SpreadSt", 6.0);
    p.speech_rms_db = j.value("speechRmsDb", -22.0);
    p.noise_floor_db = j.value("noiseFloorDb", -60.0);
    p.warmth_ratio_db = j.value("warmthRatioDb", 0.0);
    p.nasal_ratio_db = j.value("nasalRatioDb", 0.0);
    p.presence_ratio_db = j.value("presenceRatioDb", 0.0);
    p.sibilance_ratio_db = j.value("sibilanceRatioDb", -16.0);
    p.speaking_rate_sps = j.value("speakingRateSps", 4.0);
    p.voiced_fraction = j.value("voicedFraction", 0.5);
    p.voice_class = j.value("voiceClass", std::string("Balanced Male"));
    return p;
}

voicer::TargetVoiceProfile json_to_target(const json& j) {
    voicer::TargetVoiceProfile t;
    t.id = j.value("id", std::string("female_hindi_clean"));
    t.category = j.value("category", std::string("female"));
    t.median_f0_hz = j.value("medianF0Hz", 210.0);
    t.target_warmth_db = j.value("targetWarmthDb", 1.5);
    t.target_presence_db = j.value("targetPresenceDb", 1.5);
    return t;
}

json params_to_json(const voicer::RackParams& p) {
    return {
        {"highPassHz", p.high_pass_hz},
        {"noiseGateDb", p.noise_gate_db},
        {"vcAutoF0Adjust", p.vc_auto_f0_adjust},
        {"vcSemiToneShift", p.vc_semi_tone_shift},
        {"vcLengthAdjust", p.vc_length_adjust},
        {"finePitchSt", p.fine_pitch_st},
        {"fineFormantSt", p.fine_formant_st},
        {"speedRate", p.speed_rate},
        {"tremorPct", p.tremor_pct},
        {"warmthDb", p.warmth_db},
        {"nasalControlDb", p.nasal_control_db},
        {"presenceDb", p.presence_db},
        {"deEsserPct", p.de_esser_pct},
        {"breathinessPct", p.breathiness_pct},
        {"gritPct", p.grit_pct},
        {"robotPct", p.robot_pct},
        {"reverbPct", p.reverb_pct},
        {"compressionPct", p.compression_pct},
        {"bypass", p.bypass},
    };
}

voicer::RackParams json_to_params(const json& j, voicer::RackParams base = {}) {
    base.high_pass_hz = j.value("highPassHz", base.high_pass_hz);
    base.noise_gate_db = j.value("noiseGateDb", base.noise_gate_db);
    base.vc_auto_f0_adjust = j.value("vcAutoF0Adjust", base.vc_auto_f0_adjust);
    base.vc_semi_tone_shift = j.value("vcSemiToneShift", base.vc_semi_tone_shift);
    base.vc_length_adjust = j.value("vcLengthAdjust", base.vc_length_adjust);
    base.fine_pitch_st = j.value("finePitchSt", base.fine_pitch_st);
    base.fine_formant_st = j.value("fineFormantSt", base.fine_formant_st);
    base.speed_rate = j.value("speedRate", base.speed_rate);
    base.tremor_pct = j.value("tremorPct", base.tremor_pct);
    base.warmth_db = j.value("warmthDb", base.warmth_db);
    base.nasal_control_db = j.value("nasalControlDb", base.nasal_control_db);
    base.presence_db = j.value("presenceDb", base.presence_db);
    base.de_esser_pct = j.value("deEsserPct", base.de_esser_pct);
    base.breathiness_pct = j.value("breathinessPct", base.breathiness_pct);
    base.grit_pct = j.value("gritPct", base.grit_pct);
    base.robot_pct = j.value("robotPct", base.robot_pct);
    base.reverb_pct = j.value("reverbPct", base.reverb_pct);
    base.compression_pct = j.value("compressionPct", base.compression_pct);
    base.bypass = j.value("bypass", base.bypass);
    return base;
}

json devices_json() {
    auto devices = voicer::AudioHost::enumerate_devices();
    json arr = json::array();
    for (const auto& d : devices) {
        arr.push_back({
            {"id", d.id_hex},
            {"name", d.name},
            {"isDefault", d.is_default},
            {"kind", d.kind},
        });
    }
    return arr;
}

} // namespace

int main(int argc, char** argv) {
    bool list_devices = false;
    bool serve = false;
    for (int i = 1; i < argc; ++i) {
        std::string arg(argv[i]);
        if (arg == "--list-devices") list_devices = true;
        if (arg == "--serve") serve = true;
    }

    if (list_devices) {
        json out = {
            {"rubberbandVersion", RUBBERBAND_VERSION},
            {"devices", devices_json()},
        };
        std::cout << out.dump(2) << std::endl;
        return 0;
    }

    if (!serve) {
        std::cout << "voicer-audio ready (use --list-devices or --serve)" << std::endl;
        return 0;
    }

    voicer::AudioHost host;
    voicer::CalibrationEngine calibrator;
    voicer::InputProfile last_input_profile;

    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        json resp;
        try {
            json req = json::parse(line);
            auto id = req.contains("id") ? req["id"] : json(nullptr);
            std::string cmd = req.value("cmd", "");
            json args = req.value("args", json::object());
            resp["id"] = id;
            resp["ok"] = true;

            if (cmd == "ping") {
                resp["result"] = {{"status", "ready"}, {"rubberbandVersion", RUBBERBAND_VERSION}};
            } else if (cmd == "list_devices") {
                resp["result"] = {{"devices", devices_json()}};
            } else if (cmd == "load_clip") {
                std::string dry_path = args.value("dryPath", "");
                std::string conv_path = args.value("convertedPath", "");
                last_input_profile = host.load_clip(dry_path, conv_path);
                auto peaks = host.get_waveform_peaks(args.value("bins", 256));
                json result = {
                    {"inputProfile", profile_to_json(last_input_profile)},
                    {"outputProfile", profile_to_json(host.get_output_profile())},
                    {"waveformPeaks", peaks},
                };
                if (args.contains("target")) {
                    auto tgt = json_to_target(args["target"]);
                    auto cal = calibrator.calibrate(last_input_profile, tgt);
                    host.set_params(cal.params);
                    result["calibration"] = {
                        {"computedF0GapSt", cal.computed_f0_gap_st},
                        {"params", params_to_json(cal.params)},
                    };
                }
                resp["result"] = result;
            } else if (cmd == "set_converted_clip") {
                bool ok = host.set_converted_clip(args.value("convertedPath", ""));
                resp["ok"] = ok;
                if (!ok) resp["error"] = "Failed to decode converted clip";
                resp["result"] = {
                    {"loaded", ok},
                    {"outputProfile", profile_to_json(host.get_output_profile())},
                };
            } else if (cmd == "calibrate") {
                voicer::InputProfile in_prof = args.contains("inputProfile") ? json_to_profile(args["inputProfile"]) : last_input_profile;
                voicer::TargetVoiceProfile tgt = json_to_target(args.value("target", json::object()));
                auto cal = calibrator.calibrate(in_prof, tgt);
                if (args.value("apply", true)) {
                    host.set_params(cal.params);
                }
                resp["result"] = {
                    {"computedF0GapSt", cal.computed_f0_gap_st},
                    {"params", params_to_json(cal.params)},
                };
            } else if (cmd == "set_params") {
                auto updated = json_to_params(args, host.get_params());
                host.set_params(updated);
                resp["result"] = {{"params", params_to_json(updated)}};
            } else if (cmd == "set_transport") {
                host.set_transport(
                    args.value("playing", false),
                    args.value("loopEnabled", false),
                    args.value("loopStartS", 0.0),
                    args.value("loopEndS", 0.0),
                    args.value("seekS", -1.0)
                );
                auto tr = host.get_transport();
                resp["result"] = {
                    {"playing", tr.playing},
                    {"loopEnabled", tr.loop_enabled},
                    {"loopStartS", tr.loop_start_s},
                    {"loopEndS", tr.loop_end_s},
                    {"positionS", tr.position_s},
                    {"durationS", tr.duration_s},
                };
            } else if (cmd == "start_playback") {
                bool ok = host.start_playback_device(args.value("playbackDeviceId", ""));
                resp["ok"] = ok;
                if (!ok) resp["error"] = "Failed to open playback audio device";
                resp["result"] = {{"started", ok}};
            } else if (cmd == "stop_playback") {
                host.stop_playback_device();
                resp["result"] = {{"stopped", true}};
            } else if (cmd == "start_live_mic") {
                bool ok = host.start_live_mic(
                    args.value("captureDeviceId", ""),
                    args.value("playbackDeviceId", ""),
                    static_cast<uint16_t>(args.value("workerPcmPort", 0)),
                    args.value("loopbackTestMode", false)
                );
                resp["ok"] = ok;
                if (!ok) {
                    std::string herr = host.get_last_error();
                    resp["error"] = herr.empty() ? "Failed to open live mic capture/playback audio devices" : herr;
                }
                resp["result"] = {{"started", ok}};
            } else if (cmd == "stop_live_mic") {
                host.stop_live_mic();
                auto tr = host.get_transport();
                auto peaks = host.get_waveform_peaks(args.value("bins", 200));
                last_input_profile = host.get_live_input_profile();
                auto out_prof = host.get_live_output_profile();
                std::string dry_out = args.value("dryOutPath", "");
                std::string conv_out = args.value("convertedOutPath", "");
                bool saved_pair = false;
                if (tr.duration_s > 0.05 && !dry_out.empty() && !conv_out.empty()) {
                    std::string err1, err2;
                    bool ok1 = host.export_audio(dry_out, "wav", &err1, "dry");
                    bool ok2 = host.export_audio(conv_out, "wav", &err2, "converted");
                    saved_pair = ok1 && ok2;
                }
                resp["result"] = {
                    {"stopped", true},
                    {"durationS", tr.duration_s},
                    {"waveformPeaks", peaks},
                    {"inputProfile", profile_to_json(last_input_profile)},
                    {"outputProfile", profile_to_json(out_prof)},
                    {"savedPair", saved_pair},
                };
            } else if (cmd == "get_live_profiles") {
                bool has = host.has_live_profiles();
                auto in_p = host.get_live_input_profile();
                auto out_p = host.get_live_output_profile();
                json result = {
                    {"hasLiveProfiles", has},
                    {"liveProfileSeq", host.get_live_profile_seq()},
                    {"inputProfile", profile_to_json(in_p)},
                    {"outputProfile", profile_to_json(out_p)},
                };
                if (has && args.contains("target")) {
                    last_input_profile = in_p;
                    auto tgt = json_to_target(args["target"]);
                    auto cal = calibrator.calibrate(in_p, tgt);
                    if (args.value("apply", false)) {
                        host.set_params(cal.params);
                    }
                    result["calibration"] = {
                        {"computedF0GapSt", cal.computed_f0_gap_st},
                        {"params", params_to_json(cal.params)},
                    };
                }
                resp["result"] = result;
            } else if (cmd == "get_telemetry") {
                auto tel = host.get_telemetry();
                resp["result"] = {
                    {"playing", tel.playing},
                    {"liveMicActive", tel.live_mic_active},
                    {"positionS", tel.position_s},
                    {"durationS", tel.duration_s},
                    {"inputRmsDb", tel.input_rms_db},
                    {"outputRmsDb", tel.output_rms_db},
                    {"underrunCount", tel.underrun_count},
                    {"liveLatencyMs", tel.live_latency_ms},
                    {"liveZeroInput", tel.live_zero_input},
                    {"liveProfileSeq", host.get_live_profile_seq()},
                };
            } else if (cmd == "export_audio") {
                std::string err;
                std::string source_kind = args.value("sourceKind", "converted");
                bool ok = host.export_audio(args.value("outputPath", ""), args.value("format", "wav"), &err, source_kind);
                resp["ok"] = ok;
                if (!ok) resp["error"] = err;
                resp["result"] = {{"exported", ok}, {"outputPath", args.value("outputPath", "")}};
            } else if (cmd == "shutdown") {
                resp["result"] = {{"bye", true}};
                std::cout << resp.dump() << std::endl;
                break;
            } else {
                resp["ok"] = false;
                resp["error"] = "Unknown command: " + cmd;
            }
        } catch (const std::exception& ex) {
            resp = {{"ok", false}, {"error", ex.what()}};
        }
        std::cout << resp.dump() << std::endl;
    }

    return 0;
}
