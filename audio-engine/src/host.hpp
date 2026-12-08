#pragma once

#include "calibration.hpp"
#include "dsp_rack.hpp"
#include "input_analyzer.hpp"
#include "miniaudio.h"

#include <atomic>
#include <cstdint>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace voicer {

struct AudioDeviceInfo {
    std::string id_hex;
    std::string name;
    bool is_default = false;
    std::string kind; // "capture" | "playback"
};

struct TransportState {
    bool playing = false;
    bool loop_enabled = false;
    double loop_start_s = 0.0;
    double loop_end_s = 0.0;
    double position_s = 0.0;
    double duration_s = 0.0;
};

struct AudioTelemetry {
    bool playing = false;
    bool live_mic_active = false;
    double position_s = 0.0;
    double duration_s = 0.0;
    float input_rms_db = -90.0f;
    float output_rms_db = -90.0f;
    uint64_t underrun_count = 0;
    double live_latency_ms = 0.0;
    bool live_zero_input = false;
};

// Lock-free single-producer / single-consumer float ring buffer.
class SpscRingBuffer {
public:
    explicit SpscRingBuffer(size_t capacity = 262144);

    void clear();
    size_t capacity() const { return cap_; }
    size_t available_read() const;
    size_t available_write() const;
    size_t push(const float* data, size_t count);
    size_t pop(float* out, size_t count);

private:
    std::vector<float> buf_;
    size_t cap_ = 0;
    std::atomic<size_t> head_{0};
    std::atomic<size_t> tail_{0};
};

class AudioHost {
public:
    static constexpr double kEngineSampleRate = 48000.0;
    static constexpr size_t kBlockFrames = 512;

    AudioHost();
    ~AudioHost();

    static std::vector<AudioDeviceInfo> enumerate_devices();

    // Clip workflow
    InputProfile load_clip(const std::string& dry_wav_or_mp3_path, const std::string& converted_path = "");
    bool set_converted_clip(const std::string& converted_path);
    std::vector<float> get_waveform_peaks(size_t num_bins = 256) const;

    // Live parameters & transport
    void set_params(const RackParams& params);
    RackParams get_params() const;
    void set_transport(bool playing, bool loop_enabled, double loop_start_s, double loop_end_s, double seek_s = -1.0);
    TransportState get_transport() const;
    AudioTelemetry get_telemetry() const;
    std::string get_last_error() const;
    bool has_live_profiles() const;
    InputProfile get_live_input_profile() const;
    InputProfile get_live_output_profile() const;
    uint64_t get_live_profile_seq() const;
    InputProfile get_output_profile() const;

    // Real-time playback device for Recorded / TTS clip auditioning
    bool start_playback_device(const std::string& playback_device_id_hex = "");
    void stop_playback_device();

    // Live Mic duplex/bridge mode (worker_tcp_port == 0 uses local direct passthrough/DSP loopback)
    bool start_live_mic(
        const std::string& capture_device_id_hex,
        const std::string& playback_device_id_hex,
        uint16_t worker_pcm_port = 0,
        bool loopback_test_mode = false
    );
    void stop_live_mic();

    // Deterministic offline rendering & WAV/MP3 export
    std::vector<float> render_processed_clip(const std::string& source_kind = "converted");
    bool export_audio(
        const std::string& output_path,
        const std::string& format,
        std::string* err_out = nullptr,
        const std::string& source_kind = "converted"
    );

    // Exposes live underrun crossfade helper and preview frame pull for unit tests
    void render_preview_block_for_test(float* out, size_t frames) {
        on_playback_frames(out, static_cast<ma_uint32>(frames));
    }
    static void pull_with_underrun_protection(
        SpscRingBuffer& ring,
        float* out,
        size_t frames,
        bool& was_underrun,
        float& last_sample,
        uint64_t& underrun_counter
    );

private:
    static bool decode_mono_file(const std::string& path, double target_sr, std::vector<float>& out);
    static bool hex_to_device_id(const std::string& hex, ma_device_id& out_id);
    static void playback_callback(ma_device* dev, void* output, const void* input, ma_uint32 frame_count);
    static void live_capture_callback(ma_device* dev, void* output, const void* input, ma_uint32 frame_count);
    static void live_playback_callback(ma_device* dev, void* output, const void* input, ma_uint32 frame_count);

    void on_playback_frames(float* out, ma_uint32 frame_count);
    void on_live_capture_frames(const float* in, ma_uint32 frame_count);
    void on_live_playback_frames(float* out, ma_uint32 frame_count);
    void worker_bridge_loop(uint16_t port, bool loopback_test_mode);

    mutable std::mutex clip_mutex_;
    std::vector<float> dry_samples_;
    std::vector<float> converted_samples_;

    mutable std::mutex params_mutex_;
    RackParams pending_params_{};
    std::atomic<uint64_t> params_version_{0};
    uint64_t applied_params_version_{0};

    DspRack playback_rack_;
    DspRack live_pre_rack_;
    DspRack live_post_rack_;
    std::unique_ptr<RubberBand::RubberBandStretcher> clip_speed_stretcher_;
    std::vector<float> speed_in_scratch_;
    std::vector<float> speed_out_scratch_;

    std::atomic<bool> playing_{false};
    std::atomic<bool> loop_enabled_{false};
    std::atomic<size_t> loop_start_frame_{0};
    std::atomic<size_t> loop_end_frame_{0};
    std::atomic<size_t> play_cursor_{0};

    std::atomic<float> input_rms_db_{-90.0f};
    std::atomic<float> output_rms_db_{-90.0f};
    std::atomic<uint64_t> underrun_count_{0};
    std::atomic<double> live_latency_ms_{0.0};
    std::atomic<uint64_t> live_captured_frames_{0};
    std::atomic<uint64_t> live_nonzero_frames_{0};

    ma_device playback_device_{};
    bool playback_device_init_ = false;

    ma_device live_capture_device_{};
    bool live_capture_init_ = false;
    ma_device live_playback_device_{};
    bool live_playback_init_ = false;
    std::atomic<bool> live_mic_active_{false};
    std::atomic<bool> bridge_stop_{false};
    std::thread bridge_thread_;

    SpscRingBuffer capture_ring_;
    SpscRingBuffer playback_ring_;
    bool live_was_underrun_ = false;
    float live_last_sample_ = 0.0f;

    float last_playback_speed_ = 1.0f;
    mutable std::mutex live_record_mutex_;
    std::vector<float> live_dry_record_;
    std::vector<float> live_converted_record_;

    mutable std::mutex live_meta_mutex_;
    std::string last_error_;
    InputProfile live_input_profile_;
    InputProfile live_output_profile_;
    std::atomic<uint64_t> live_profile_seq_{0};
    InputProfile clip_output_profile_;
};

} // namespace voicer
