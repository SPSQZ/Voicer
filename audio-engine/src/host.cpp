#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>

#include "host.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstring>
#include <filesystem>

namespace voicer {

namespace {

std::string bytes_to_hex(const void* data, size_t len) {
    static const char* kHex = "0123456789abcdef";
    const auto* p = static_cast<const unsigned char*>(data);
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kHex[(p[i] >> 4) & 0xF]);
        out.push_back(kHex[p[i] & 0xF]);
    }
    return out;
}

int hex_val(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

float rms_db(const float* buf, size_t n) {
    if (!buf || n == 0) return -90.0f;
    double sq = 0.0;
    for (size_t i = 0; i < n; ++i) {
        double v = static_cast<double>(buf[i]);
        sq += v * v;
    }
    double r = std::sqrt(sq / static_cast<double>(n));
    return static_cast<float>(std::clamp(20.0 * std::log10(std::max(r, 1e-6)), -90.0, 0.0));
}

std::wstring utf8_to_wide(const std::string& str) {
    if (str.empty()) return {};
    int needed = MultiByteToWideChar(CP_UTF8, 0, str.c_str(), -1, nullptr, 0);
    std::wstring w(static_cast<size_t>(std::max(needed, 1)), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, str.c_str(), -1, w.data(), needed);
    if (!w.empty() && w.back() == L'\0') w.pop_back();
    return w;
}

bool encode_mp3_media_foundation(const std::string& path, const std::vector<float>& mono_48k, std::string* err_out) {
    HRESULT hr_com = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    bool should_uninit_com = (hr_com == S_OK || hr_com == S_FALSE);

    HRESULT hr = MFStartup(MF_VERSION);
    if (FAILED(hr)) {
        if (err_out) *err_out = "MFStartup failed";
        if (should_uninit_com) CoUninitialize();
        return false;
    }

    IMFCollection* avail_types = nullptr;
    IMFMediaType* out_type = nullptr;
    IMFMediaType* in_type = nullptr;
    IMFSinkWriter* writer = nullptr;
    DWORD stream_idx = 0;
    bool ok = false;

    do {
        hr = MFTranscodeGetAudioOutputAvailableTypes(MFAudioFormat_MP3, MFT_ENUM_FLAG_ALL, nullptr, &avail_types);
        if (FAILED(hr) || !avail_types) {
            if (err_out) *err_out = "Windows MP3 encoder unavailable";
            break;
        }

        DWORD count = 0;
        avail_types->GetElementCount(&count);
        UINT32 best_score = 0;
        for (DWORD i = 0; i < count; ++i) {
            IUnknown* unk = nullptr;
            if (SUCCEEDED(avail_types->GetElement(i, &unk)) && unk) {
                IMFMediaType* cand = nullptr;
                if (SUCCEEDED(unk->QueryInterface(IID_PPV_ARGS(&cand))) && cand) {
                    UINT32 sr = 0, ch = 0, bps = 0;
                    cand->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &sr);
                    cand->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &ch);
                    cand->GetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, &bps);
                    // Prefer 48kHz or 44.1kHz, 1 or 2 channels, >= 128 kbps (16000 B/s)
                    UINT32 score = bps;
                    if (sr == 48000) score += 200000;
                    else if (sr == 44100) score += 150000;
                    if (ch == 1) score += 50000;
                    if (score > best_score) {
                        if (out_type) out_type->Release();
                        out_type = cand;
                        out_type->AddRef();
                        best_score = score;
                    }
                    cand->Release();
                }
                unk->Release();
            }
        }

        if (!out_type) {
            if (err_out) *err_out = "No compatible MP3 output media type found";
            break;
        }

        UINT32 out_ch = 1;
        UINT32 out_sr = 48000;
        out_type->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &out_ch);
        out_type->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &out_sr);

        std::wstring wpath = utf8_to_wide(path);
        hr = MFCreateSinkWriterFromURL(wpath.c_str(), nullptr, nullptr, &writer);
        if (FAILED(hr) || !writer) {
            if (err_out) *err_out = "MFCreateSinkWriterFromURL failed for MP3";
            break;
        }

        hr = writer->AddStream(out_type, &stream_idx);
        if (FAILED(hr)) {
            if (err_out) *err_out = "SinkWriter AddStream failed";
            break;
        }

        hr = MFCreateMediaType(&in_type);
        if (FAILED(hr)) break;
        in_type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        in_type->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
        in_type->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
        in_type->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, 48000);
        in_type->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, 1);
        in_type->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, 2);
        in_type->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, 48000 * 2);

        hr = writer->SetInputMediaType(stream_idx, in_type, nullptr);
        if (FAILED(hr)) {
            // Fallback: match channels/sample-rate directly if MFT requires stereo/44.1kHz input
            in_type->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, out_ch);
            in_type->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, out_sr);
            in_type->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, out_ch * 2);
            in_type->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, out_sr * out_ch * 2);
            hr = writer->SetInputMediaType(stream_idx, in_type, nullptr);
            if (FAILED(hr)) {
                if (err_out) *err_out = "SinkWriter SetInputMediaType failed";
                break;
            }
        }

        UINT32 final_in_ch = 1, final_in_sr = 48000;
        in_type->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &final_in_ch);
        in_type->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &final_in_sr);

        std::vector<float> resampled = mono_48k;
        if (final_in_sr != 48000) {
            size_t target_len = static_cast<size_t>(
                static_cast<double>(mono_48k.size()) * static_cast<double>(final_in_sr) / 48000.0
            );
            resampled.resize(std::max<size_t>(target_len, 1));
            for (size_t i = 0; i < resampled.size(); ++i) {
                double src_pos = static_cast<double>(i) * 48000.0 / static_cast<double>(final_in_sr);
                size_t idx0 = std::min(static_cast<size_t>(src_pos), mono_48k.size() - 1);
                size_t idx1 = std::min(idx0 + 1, mono_48k.size() - 1);
                double frac = src_pos - static_cast<double>(idx0);
                resampled[i] = static_cast<float>(mono_48k[idx0] * (1.0 - frac) + mono_48k[idx1] * frac);
            }
        }

        hr = writer->BeginWriting();
        if (FAILED(hr)) {
            if (err_out) *err_out = "SinkWriter BeginWriting failed";
            break;
        }

        const size_t chunk_frames = 4096;
        LONGLONG pts = 0;
        for (size_t pos = 0; pos < resampled.size(); pos += chunk_frames) {
            size_t frames = std::min(chunk_frames, resampled.size() - pos);
            DWORD bytes = static_cast<DWORD>(frames * final_in_ch * sizeof(int16_t));

            IMFSample* sample = nullptr;
            IMFMediaBuffer* buffer = nullptr;
            if (FAILED(MFCreateMemoryBuffer(bytes, &buffer)) || !buffer) break;
            BYTE* ptr = nullptr;
            if (SUCCEEDED(buffer->Lock(&ptr, nullptr, nullptr)) && ptr) {
                auto* pcm = reinterpret_cast<int16_t*>(ptr);
                for (size_t f = 0; f < frames; ++f) {
                    float v = std::clamp(resampled[pos + f], -1.0f, 1.0f);
                    int16_t iv = static_cast<int16_t>(std::lrint(v * 32767.0f));
                    for (UINT32 c = 0; c < final_in_ch; ++c) {
                        pcm[f * final_in_ch + c] = iv;
                    }
                }
                buffer->Unlock();
                buffer->SetCurrentLength(bytes);
            }

            if (SUCCEEDED(MFCreateSample(&sample)) && sample) {
                sample->AddBuffer(buffer);
                LONGLONG dur = static_cast<LONGLONG>(frames) * 10000000LL / static_cast<LONGLONG>(final_in_sr);
                sample->SetSampleTime(pts);
                sample->SetSampleDuration(dur);
                pts += dur;
                writer->WriteSample(stream_idx, sample);
                sample->Release();
            }
            buffer->Release();
        }

        hr = writer->Finalize();
        ok = SUCCEEDED(hr);
        if (!ok && err_out) {
            *err_out = "SinkWriter Finalize failed";
        }
    } while (false);

    if (writer) writer->Release();
    if (in_type) in_type->Release();
    if (out_type) out_type->Release();
    if (avail_types) avail_types->Release();
    MFShutdown();
    if (should_uninit_com) CoUninitialize();
    return ok;
}

} // namespace

// ----------------- SpscRingBuffer -----------------

SpscRingBuffer::SpscRingBuffer(size_t capacity) : buf_(capacity + 1, 0.0f), cap_(capacity + 1) {}

void SpscRingBuffer::clear() {
    head_.store(0, std::memory_order_relaxed);
    tail_.store(0, std::memory_order_relaxed);
}

size_t SpscRingBuffer::available_read() const {
    size_t h = head_.load(std::memory_order_acquire);
    size_t t = tail_.load(std::memory_order_relaxed);
    return (h >= t) ? (h - t) : (cap_ - t + h);
}

size_t SpscRingBuffer::available_write() const {
    return (cap_ - 1) - available_read();
}

size_t SpscRingBuffer::push(const float* data, size_t count) {
    size_t avail = available_write();
    size_t to_write = std::min(count, avail);
    size_t h = head_.load(std::memory_order_relaxed);
    for (size_t i = 0; i < to_write; ++i) {
        buf_[h] = data[i];
        h = (h + 1) % cap_;
    }
    head_.store(h, std::memory_order_release);
    return to_write;
}

size_t SpscRingBuffer::pop(float* out, size_t count) {
    size_t avail = available_read();
    size_t to_read = std::min(count, avail);
    size_t t = tail_.load(std::memory_order_relaxed);
    for (size_t i = 0; i < to_read; ++i) {
        out[i] = buf_[t];
        t = (t + 1) % cap_;
    }
    tail_.store(t, std::memory_order_release);
    return to_read;
}

// ----------------- AudioHost -----------------

AudioHost::AudioHost() : capture_ring_(kEngineSampleRate * 4), playback_ring_(kEngineSampleRate * 4) {
    playback_rack_.prepare(kEngineSampleRate, kBlockFrames * 4);
    live_pre_rack_.prepare(kEngineSampleRate, kBlockFrames * 4);
    live_post_rack_.prepare(kEngineSampleRate, kBlockFrames * 4);

    using RB = RubberBand::RubberBandStretcher;
    clip_speed_stretcher_ = std::make_unique<RB>(
        static_cast<size_t>(kEngineSampleRate),
        1,
        RB::OptionProcessRealTime | RB::OptionPitchHighQuality | RB::OptionFormantPreserved | RB::OptionEngineFiner
    );
    clip_speed_stretcher_->setMaxProcessSize(kBlockFrames * 4);
    speed_in_scratch_.assign(kBlockFrames * 4, 0.0f);
    speed_out_scratch_.assign(kBlockFrames * 4, 0.0f);
}

AudioHost::~AudioHost() {
    stop_live_mic();
    stop_playback_device();
}

std::vector<AudioDeviceInfo> AudioHost::enumerate_devices() {
    std::vector<AudioDeviceInfo> result;
    ma_context ctx;
    if (ma_context_init(nullptr, 0, nullptr, &ctx) != MA_SUCCESS) {
        return result;
    }

    ma_device_info* playback_infos = nullptr;
    ma_uint32 playback_count = 0;
    ma_device_info* capture_infos = nullptr;
    ma_uint32 capture_count = 0;

    if (ma_context_get_devices(&ctx, &playback_infos, &playback_count, &capture_infos, &capture_count) == MA_SUCCESS) {
        for (ma_uint32 i = 0; i < capture_count; ++i) {
            result.push_back(AudioDeviceInfo{
                bytes_to_hex(&capture_infos[i].id, sizeof(ma_device_id)),
                capture_infos[i].name,
                capture_infos[i].isDefault != 0,
                "capture",
            });
        }
        for (ma_uint32 i = 0; i < playback_count; ++i) {
            result.push_back(AudioDeviceInfo{
                bytes_to_hex(&playback_infos[i].id, sizeof(ma_device_id)),
                playback_infos[i].name,
                playback_infos[i].isDefault != 0,
                "playback",
            });
        }
    }

    ma_context_uninit(&ctx);
    return result;
}

bool AudioHost::hex_to_device_id(const std::string& hex, ma_device_id& out_id) {
    if (hex.size() != sizeof(ma_device_id) * 2) return false;
    auto* dst = reinterpret_cast<unsigned char*>(&out_id);
    for (size_t i = 0; i < sizeof(ma_device_id); ++i) {
        int hi = hex_val(hex[2 * i]);
        int lo = hex_val(hex[2 * i + 1]);
        if (hi < 0 || lo < 0) return false;
        dst[i] = static_cast<unsigned char>((hi << 4) | lo);
    }
    return true;
}

bool AudioHost::decode_mono_file(const std::string& path, double target_sr, std::vector<float>& out) {
    ma_decoder_config cfg = ma_decoder_config_init(ma_format_f32, 1, static_cast<ma_uint32>(target_sr));
    ma_decoder dec;
    if (ma_decoder_init_file(path.c_str(), &cfg, &dec) != MA_SUCCESS) {
        return false;
    }

    out.clear();
    std::vector<float> chunk(16384);
    for (;;) {
        ma_uint64 read_frames = 0;
        ma_result rc = ma_decoder_read_pcm_frames(&dec, chunk.data(), chunk.size(), &read_frames);
        if (read_frames > 0) {
            out.insert(out.end(), chunk.begin(), chunk.begin() + static_cast<ptrdiff_t>(read_frames));
        }
        if (rc != MA_SUCCESS || read_frames == 0) {
            break;
        }
    }
    ma_decoder_uninit(&dec);
    return !out.empty();
}

InputProfile AudioHost::load_clip(const std::string& dry_wav_or_mp3_path, const std::string& converted_path) {
    std::vector<float> dry;
    if (!decode_mono_file(dry_wav_or_mp3_path, kEngineSampleRate, dry)) {
        return InputProfile{};
    }

    std::vector<float> conv = dry;
    bool has_separate_conv = false;
    if (!converted_path.empty()) {
        std::vector<float> decoded_conv;
        if (decode_mono_file(converted_path, kEngineSampleRate, decoded_conv)) {
            conv = std::move(decoded_conv);
            has_separate_conv = true;
        }
    }

    InputAnalyzer analyzer;
    InputProfile profile = analyzer.analyze(dry, kEngineSampleRate);
    InputProfile out_prof = has_separate_conv ? analyzer.analyze(conv, kEngineSampleRate) : profile;

    {
        std::lock_guard<std::mutex> lock(clip_mutex_);
        dry_samples_ = std::move(dry);
        converted_samples_ = std::move(conv);
        play_cursor_.store(0, std::memory_order_relaxed);
        loop_start_frame_.store(0, std::memory_order_relaxed);
        loop_end_frame_.store(converted_samples_.size(), std::memory_order_relaxed);
        if (clip_speed_stretcher_) {
            clip_speed_stretcher_->reset();
        }
    }
    {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        clip_output_profile_ = out_prof;
    }
    return profile;
}

bool AudioHost::set_converted_clip(const std::string& converted_path) {
    std::vector<float> conv;
    if (!decode_mono_file(converted_path, kEngineSampleRate, conv)) {
        return false;
    }
    InputAnalyzer analyzer;
    InputProfile out_prof = analyzer.analyze(conv, kEngineSampleRate);
    {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        clip_output_profile_ = out_prof;
    }
    std::lock_guard<std::mutex> lock(clip_mutex_);
    converted_samples_ = std::move(conv);
    if (play_cursor_.load() >= converted_samples_.size()) {
        play_cursor_.store(0, std::memory_order_relaxed);
    }
    if (loop_end_frame_.load() == 0 || loop_end_frame_.load() > converted_samples_.size()) {
        loop_end_frame_.store(converted_samples_.size(), std::memory_order_relaxed);
    }
    if (clip_speed_stretcher_) {
        clip_speed_stretcher_->reset();
    }
    return true;
}

std::vector<float> AudioHost::get_waveform_peaks(size_t num_bins) const {
    std::lock_guard<std::mutex> lock(clip_mutex_);
    const auto& src = dry_samples_.empty() ? converted_samples_ : dry_samples_;
    if (src.empty() || num_bins == 0) return {};

    std::vector<float> peaks(num_bins, 0.0f);
    for (size_t b = 0; b < num_bins; ++b) {
        size_t i0 = (b * src.size()) / num_bins;
        size_t i1 = std::max(i0 + 1, ((b + 1) * src.size()) / num_bins);
        i1 = std::min(i1, src.size());
        float pk = 0.0f;
        for (size_t i = i0; i < i1; ++i) {
            pk = std::max(pk, std::abs(src[i]));
        }
        peaks[b] = pk;
    }
    return peaks;
}

void AudioHost::set_params(const RackParams& params) {
    {
        std::lock_guard<std::mutex> lock(params_mutex_);
        pending_params_ = params;
    }
    params_version_.fetch_add(1, std::memory_order_release);
}

RackParams AudioHost::get_params() const {
    std::lock_guard<std::mutex> lock(params_mutex_);
    return pending_params_;
}

void AudioHost::set_transport(bool playing, bool loop_enabled, double loop_start_s, double loop_end_s, double seek_s) {
    std::lock_guard<std::mutex> lock(clip_mutex_);
    size_t max_frames = converted_samples_.size();
    loop_enabled_.store(loop_enabled, std::memory_order_relaxed);
    size_t ls = static_cast<size_t>(std::max(0.0, loop_start_s) * kEngineSampleRate);
    size_t le = (loop_end_s > loop_start_s)
        ? static_cast<size_t>(loop_end_s * kEngineSampleRate)
        : max_frames;
    ls = std::min(ls, max_frames);
    le = std::min(std::max(le, ls), max_frames);
    loop_start_frame_.store(ls, std::memory_order_relaxed);
    loop_end_frame_.store(le, std::memory_order_relaxed);

    if (seek_s >= 0.0) {
        size_t target = static_cast<size_t>(seek_s * kEngineSampleRate);
        play_cursor_.store(std::min(target, max_frames), std::memory_order_relaxed);
        if (clip_speed_stretcher_) {
            clip_speed_stretcher_->reset();
        }
    }
    playing_.store(playing, std::memory_order_release);
}

TransportState AudioHost::get_transport() const {
    std::lock_guard<std::mutex> lock(clip_mutex_);
    TransportState ts;
    ts.playing = playing_.load(std::memory_order_relaxed);
    ts.loop_enabled = loop_enabled_.load(std::memory_order_relaxed);
    ts.loop_start_s = static_cast<double>(loop_start_frame_.load(std::memory_order_relaxed)) / kEngineSampleRate;
    ts.loop_end_s = static_cast<double>(loop_end_frame_.load(std::memory_order_relaxed)) / kEngineSampleRate;
    ts.position_s = static_cast<double>(play_cursor_.load(std::memory_order_relaxed)) / kEngineSampleRate;
    ts.duration_s = static_cast<double>(converted_samples_.size()) / kEngineSampleRate;
    return ts;
}

AudioTelemetry AudioHost::get_telemetry() const {
    AudioTelemetry t;
    auto tr = get_transport();
    t.playing = tr.playing;
    t.live_mic_active = live_mic_active_.load(std::memory_order_relaxed);
    t.position_s = tr.position_s;
    t.duration_s = tr.duration_s;
    t.input_rms_db = input_rms_db_.load(std::memory_order_relaxed);
    t.output_rms_db = output_rms_db_.load(std::memory_order_relaxed);
    t.underrun_count = underrun_count_.load(std::memory_order_relaxed);
    t.live_latency_ms = live_latency_ms_.load(std::memory_order_relaxed);
    uint64_t cap_frames = live_captured_frames_.load(std::memory_order_relaxed);
    uint64_t nz_frames = live_nonzero_frames_.load(std::memory_order_relaxed);
    t.live_zero_input = t.live_mic_active && (cap_frames >= static_cast<uint64_t>(kEngineSampleRate)) && (nz_frames == 0);
    return t;
}

std::string AudioHost::get_last_error() const {
    std::lock_guard<std::mutex> lk(live_meta_mutex_);
    return last_error_;
}

bool AudioHost::has_live_profiles() const {
    return live_profile_seq_.load(std::memory_order_acquire) > 0;
}

InputProfile AudioHost::get_live_input_profile() const {
    std::lock_guard<std::mutex> lk(live_meta_mutex_);
    return live_input_profile_;
}

InputProfile AudioHost::get_live_output_profile() const {
    std::lock_guard<std::mutex> lk(live_meta_mutex_);
    return live_output_profile_;
}

uint64_t AudioHost::get_live_profile_seq() const {
    return live_profile_seq_.load(std::memory_order_acquire);
}

InputProfile AudioHost::get_output_profile() const {
    std::lock_guard<std::mutex> lk(live_meta_mutex_);
    return clip_output_profile_;
}

void AudioHost::playback_callback(ma_device* dev, void* output, const void* /*input*/, ma_uint32 frame_count) {
    auto* self = static_cast<AudioHost*>(dev->pUserData);
    self->on_playback_frames(static_cast<float*>(output), frame_count);
}

void AudioHost::on_playback_frames(float* out, ma_uint32 frame_count) {
    std::fill_n(out, frame_count, 0.0f);

    uint64_t ver = params_version_.load(std::memory_order_acquire);
    if (ver != applied_params_version_) {
        std::unique_lock<std::mutex> lk(params_mutex_, std::try_to_lock);
        if (lk.owns_lock()) {
            playback_rack_.set_params(pending_params_);
            applied_params_version_ = ver;
        }
    }

    if (!playing_.load(std::memory_order_acquire)) {
        output_rms_db_.store(-90.0f, std::memory_order_relaxed);
        return;
    }

    std::unique_lock<std::mutex> clip_lk(clip_mutex_, std::try_to_lock);
    if (!clip_lk.owns_lock()) {
        return;
    }

    bool bypass = playback_rack_.params().bypass;
    const auto& buf = (bypass && !dry_samples_.empty()) ? dry_samples_ : converted_samples_;
    if (buf.empty()) {
        playing_.store(false, std::memory_order_relaxed);
        return;
    }

    bool looping = loop_enabled_.load(std::memory_order_relaxed);
    size_t l_start = std::min(loop_start_frame_.load(std::memory_order_relaxed), buf.size());
    size_t l_end = std::min(loop_end_frame_.load(std::memory_order_relaxed), buf.size());
    if (l_end <= l_start) {
        l_start = 0;
        l_end = buf.size();
    }

    size_t cursor = play_cursor_.load(std::memory_order_relaxed);
    if (looping && (cursor < l_start || cursor >= l_end)) {
        cursor = l_start;
    }

    float speed = playback_rack_.params().speed_rate;
    bool stretch_active = (std::abs(speed - 1.0f) > 0.01f) && clip_speed_stretcher_;
    if (!stretch_active) {
        if (std::abs(last_playback_speed_ - 1.0f) > 0.01f && clip_speed_stretcher_) {
            clip_speed_stretcher_->reset();
        }
        for (ma_uint32 i = 0; i < frame_count; ++i) {
            if (looping) {
                if (cursor >= l_end) {
                    cursor = l_start;
                }
                out[i] = buf[cursor++];
            } else {
                if (cursor >= buf.size()) {
                    playing_.store(false, std::memory_order_relaxed);
                    cursor = 0;
                    break;
                }
                out[i] = buf[cursor++];
            }
        }
    } else {
        double ratio = 1.0 / std::clamp(static_cast<double>(speed), 0.5, 2.0);
        clip_speed_stretcher_->setTimeRatio(ratio);
        size_t chunk_cap = std::min<size_t>(speed_in_scratch_.size(), kBlockFrames);
        int safety_iters = 0;
        while (clip_speed_stretcher_->available() < static_cast<int>(frame_count) && safety_iters < 16) {
            ++safety_iters;
            size_t got = 0;
            bool reached_end = false;
            for (size_t i = 0; i < chunk_cap; ++i) {
                if (looping) {
                    if (cursor >= l_end) cursor = l_start;
                    speed_in_scratch_[got++] = buf[cursor++];
                } else {
                    if (cursor >= buf.size()) {
                        reached_end = true;
                        break;
                    }
                    speed_in_scratch_[got++] = buf[cursor++];
                }
            }
            if (got > 0) {
                const float* in_ptr = speed_in_scratch_.data();
                clip_speed_stretcher_->process(&in_ptr, got, reached_end);
            }
            if (reached_end) {
                if (got == 0 && clip_speed_stretcher_->available() <= 0) {
                    playing_.store(false, std::memory_order_relaxed);
                    cursor = 0;
                    clip_speed_stretcher_->reset();
                }
                break;
            }
        }
        int avail = clip_speed_stretcher_->available();
        if (avail > 0) {
            size_t want = std::min<size_t>(static_cast<size_t>(avail), frame_count);
            float* out_ptr = out;
            clip_speed_stretcher_->retrieve(&out_ptr, want);
        }
    }
    last_playback_speed_ = speed;
    play_cursor_.store(cursor, std::memory_order_relaxed);

    input_rms_db_.store(rms_db(out, frame_count), std::memory_order_relaxed);
    if (bypass && !dry_samples_.empty()) {
        // Bypass already selected dry buffer; pass through rack smoothly
        playback_rack_.process_post_vc(out, frame_count);
    } else {
        playback_rack_.process_post_vc(out, frame_count);
    }
    output_rms_db_.store(rms_db(out, frame_count), std::memory_order_relaxed);
}

bool AudioHost::start_playback_device(const std::string& playback_device_id_hex) {
    stop_playback_device();
    ma_device_config cfg = ma_device_config_init(ma_device_type_playback);
    cfg.playback.format = ma_format_f32;
    cfg.playback.channels = 1;
    cfg.sampleRate = static_cast<ma_uint32>(kEngineSampleRate);
    cfg.periodSizeInFrames = static_cast<ma_uint32>(kBlockFrames);
    cfg.dataCallback = playback_callback;
    cfg.pUserData = this;

    ma_device_id dev_id{};
    if (!playback_device_id_hex.empty() && hex_to_device_id(playback_device_id_hex, dev_id)) {
        cfg.playback.pDeviceID = &dev_id;
    }

    if (ma_device_init(nullptr, &cfg, &playback_device_) != MA_SUCCESS) {
        return false;
    }
    playback_device_init_ = true;
    if (ma_device_start(&playback_device_) != MA_SUCCESS) {
        stop_playback_device();
        return false;
    }
    return true;
}

void AudioHost::stop_playback_device() {
    if (playback_device_init_) {
        ma_device_uninit(&playback_device_);
        playback_device_init_ = false;
    }
}

void AudioHost::pull_with_underrun_protection(
    SpscRingBuffer& ring,
    float* out,
    size_t frames,
    bool& was_underrun,
    float& last_sample,
    uint64_t& underrun_counter
) {
    size_t avail = ring.available_read();
    if (avail >= frames) {
        ring.pop(out, frames);
        if (was_underrun) {
            size_t fade = std::min<size_t>(64, frames);
            for (size_t i = 0; i < fade; ++i) {
                float alpha = static_cast<float>(i + 1) / static_cast<float>(fade);
                out[i] = out[i] * alpha + last_sample * (1.0f - alpha);
            }
            was_underrun = false;
        }
        if (frames > 0) last_sample = out[frames - 1];
        return;
    }

    // Partial or empty buffer: fade smoothly to 0 to eliminate harsh clicks
    size_t got = ring.pop(out, avail);
    if (got > 0) {
        last_sample = out[got - 1];
    }
    size_t remain = frames - got;
    size_t fade = std::min<size_t>(64, remain);
    for (size_t i = 0; i < fade; ++i) {
        float g = 1.0f - static_cast<float>(i + 1) / static_cast<float>(fade);
        out[got + i] = last_sample * g;
    }
    for (size_t i = fade; i < remain; ++i) {
        out[got + i] = 0.0f;
    }
    last_sample = 0.0f;
    if (!was_underrun) {
        ++underrun_counter;
        was_underrun = true;
    }
}

void AudioHost::live_capture_callback(ma_device* dev, void* /*output*/, const void* input, ma_uint32 frame_count) {
    auto* self = static_cast<AudioHost*>(dev->pUserData);
    self->on_live_capture_frames(static_cast<const float*>(input), frame_count);
}

void AudioHost::live_playback_callback(ma_device* dev, void* output, const void* /*input*/, ma_uint32 frame_count) {
    auto* self = static_cast<AudioHost*>(dev->pUserData);
    self->on_live_playback_frames(static_cast<float*>(output), frame_count);
}

void AudioHost::on_live_capture_frames(const float* in, ma_uint32 frame_count) {
    if (in && frame_count > 0) {
        live_captured_frames_.fetch_add(frame_count, std::memory_order_relaxed);
        for (ma_uint32 i = 0; i < frame_count; ++i) {
            if (std::abs(in[i]) > 1e-6f) {
                live_nonzero_frames_.fetch_add(1, std::memory_order_relaxed);
                break;
            }
        }
        input_rms_db_.store(rms_db(in, frame_count), std::memory_order_relaxed);
        capture_ring_.push(in, frame_count);
    }
}

void AudioHost::on_live_playback_frames(float* out, ma_uint32 frame_count) {
    std::fill_n(out, frame_count, 0.0f);
    uint64_t ver = params_version_.load(std::memory_order_acquire);
    if (ver != applied_params_version_) {
        std::unique_lock<std::mutex> lk(params_mutex_, std::try_to_lock);
        if (lk.owns_lock()) {
            live_post_rack_.set_params(pending_params_);
            applied_params_version_ = ver;
        }
    }

    uint64_t u_cnt = underrun_count_.load(std::memory_order_relaxed);
    pull_with_underrun_protection(playback_ring_, out, frame_count, live_was_underrun_, live_last_sample_, u_cnt);
    underrun_count_.store(u_cnt, std::memory_order_relaxed);

    live_post_rack_.process_post_vc(out, frame_count);
    output_rms_db_.store(rms_db(out, frame_count), std::memory_order_relaxed);
}

void AudioHost::worker_bridge_loop(uint16_t port, bool loopback_test_mode) {
    SOCKET sock = INVALID_SOCKET;
    WSADATA wsa{};
    bool wsa_init = false;
    auto try_connect = [&]() {
        if (port == 0 || loopback_test_mode || sock != INVALID_SOCKET) return;
        if (!wsa_init) {
            if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return;
            wsa_init = true;
        }
        SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (s == INVALID_SOCKET) return;
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        if (connect(s, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) {
            sock = s;
        } else {
            closesocket(s);
        }
    };
    try_connect();

    const bool direct_monitor_mode = (port == 0 || loopback_test_mode);
    const size_t chunk_48k = direct_monitor_mode ? kBlockFrames : 36000; // 10.6 ms direct check vs 750 ms GPU hop (RTF < 0.85)
    std::vector<float> buf48(chunk_48k, 0.0f);
    std::vector<float> conv48(chunk_48k, 0.0f);
    std::vector<float> buf24(chunk_48k / 2, 0.0f);

    DspRack rec_post_rack;
    rec_post_rack.prepare(kEngineSampleRate, kBlockFrames * 4);
    InputAnalyzer rolling_analyzer;
    std::vector<float> rolling_in;
    std::vector<float> rolling_out;
    rolling_in.reserve(static_cast<size_t>(kEngineSampleRate * 2.5));
    rolling_out.reserve(static_cast<size_t>(kEngineSampleRate * 2.5));
    size_t samples_since_analysis = 0;
    const size_t analysis_interval = static_cast<size_t>(kEngineSampleRate * 1.5);
    const size_t analysis_window = static_cast<size_t>(kEngineSampleRate * 2.0);
    float prev_agc_gain = 1.0f;
    auto apply_mic_agc = [&](float* buf, size_t n) {
        float pk = 0.0f;
        for (size_t i = 0; i < n; ++i) {
            pk = std::max(pk, std::abs(buf[i]));
        }
        // Only boost speech cleanly above room noise floor (> -44 dBFS); keep gain <= 6x to avoid hiss pumping
        float tgt_gain = (pk > 0.006f) ? std::clamp(0.22f / pk, 1.0f, 6.0f) : 1.0f;
        size_t ramp = std::min<size_t>(256, n);
        for (size_t i = 0; i < n; ++i) {
            float g = (i < ramp) ? (prev_agc_gain + (tgt_gain - prev_agc_gain) * static_cast<float>(i + 1) / static_cast<float>(ramp)) : tgt_gain;
            buf[i] = std::clamp(buf[i] * g, -0.95f, 0.95f);
        }
        prev_agc_gain = tgt_gain;
    };

    // 15-tap Hamming-windowed sinc half-band FIR for clean anti-aliased 48kHz <-> 24kHz conversion
    constexpr int kFirRadius = 7;
    constexpr int kFirLen = 2 * kFirRadius + 1;
    std::array<float, kFirLen> fir_taps{};
    float fir_sum = 0.0f;
    constexpr double kFirPi = 3.14159265358979323846;
    for (int k = 0; k < kFirLen; ++k) {
        int n = k - kFirRadius;
        double w = 0.54 - 0.46 * std::cos(2.0 * kFirPi * k / (kFirLen - 1));
        double h = (n == 0) ? 0.46 : std::sin(kFirPi * 0.46 * n) / (kFirPi * n);
        fir_taps[k] = static_cast<float>(w * h);
        fir_sum += fir_taps[k];
    }
    for (float& t : fir_taps) t /= fir_sum;
    std::vector<float> decim_hist(kFirLen - 1, 0.0f);
    std::vector<float> interp_hist(kFirLen - 1, 0.0f);

    while (!bridge_stop_.load(std::memory_order_acquire)) {
        if (capture_ring_.available_read() < chunk_48k) {
            std::this_thread::sleep_for(std::chrono::milliseconds(4));
            continue;
        }
        auto t0 = std::chrono::steady_clock::now();
        capture_ring_.pop(buf48.data(), chunk_48k);

        RackParams cur_p = get_params();
        RackParams pre_p = cur_p;
        if (!direct_monitor_mode) {
            pre_p.noise_gate_db = std::max(pre_p.noise_gate_db, -54.0f);
        }
        live_pre_rack_.set_params(pre_p);
        rec_post_rack.set_params(cur_p);

        // Save untouched original input audio & feed rolling input analyzer
        {
            std::lock_guard<std::mutex> rl(live_record_mutex_);
            live_dry_record_.insert(live_dry_record_.end(), buf48.begin(), buf48.end());
        }
        rolling_in.insert(rolling_in.end(), buf48.begin(), buf48.end());
        if (rolling_in.size() > analysis_window) {
            rolling_in.erase(rolling_in.begin(), rolling_in.begin() + static_cast<ptrdiff_t>(rolling_in.size() - analysis_window));
        }

        if (direct_monitor_mode || cur_p.bypass) {
            conv48 = buf48;
            if (!cur_p.bypass) {
                apply_mic_agc(conv48.data(), chunk_48k);
                live_pre_rack_.process_pre_vc(conv48.data(), chunk_48k);
            }
            playback_ring_.push(conv48.data(), chunk_48k);
        } else {
            if (sock == INVALID_SOCKET) {
                try_connect();
            }
            std::vector<float> pre48 = buf48;
            apply_mic_agc(pre48.data(), chunk_48k);
            live_pre_rack_.process_pre_vc(pre48.data(), chunk_48k);
            bool sent_ok = false;

            if (sock != INVALID_SOCKET) {
                auto sample_at = [&](const std::vector<float>& hist, const std::vector<float>& cur_buf, ptrdiff_t idx) -> float {
                    if (idx < 0) {
                        ptrdiff_t hi = static_cast<ptrdiff_t>(hist.size()) + idx;
                        return (hi >= 0) ? hist[static_cast<size_t>(hi)] : 0.0f;
                    }
                    return (static_cast<size_t>(idx) < cur_buf.size()) ? cur_buf[static_cast<size_t>(idx)] : cur_buf.back();
                };
                for (size_t i = 0; i < buf24.size(); ++i) {
                    ptrdiff_t center = static_cast<ptrdiff_t>(2 * i) - kFirRadius;
                    float acc = 0.0f;
                    for (int k = 0; k < kFirLen; ++k) {
                        acc += fir_taps[k] * sample_at(decim_hist, pre48, center + k - kFirRadius);
                    }
                    buf24[i] = acc;
                }
                std::copy(pre48.end() - static_cast<ptrdiff_t>(decim_hist.size()), pre48.end(), decim_hist.begin());

                uint32_t payload_bytes = static_cast<uint32_t>(buf24.size() * sizeof(float));
                uint32_t hdr = htonl(payload_bytes);
                if (send(sock, reinterpret_cast<const char*>(&hdr), 4, 0) == 4 &&
                    send(sock, reinterpret_cast<const char*>(buf24.data()), static_cast<int>(payload_bytes), 0) == static_cast<int>(payload_bytes)) {
                    uint32_t resp_hdr = 0;
                    int got_h = recv(sock, reinterpret_cast<char*>(&resp_hdr), 4, MSG_WAITALL);
                    uint32_t resp_bytes = (got_h == 4) ? ntohl(resp_hdr) : 0;
                    if (resp_bytes == payload_bytes) {
                        int got_b = recv(sock, reinterpret_cast<char*>(buf24.data()), static_cast<int>(resp_bytes), MSG_WAITALL);
                        if (got_b == static_cast<int>(resp_bytes)) {
                            std::vector<float> zero_stuffed(chunk_48k, 0.0f);
                            for (size_t i = 0; i < buf24.size(); ++i) {
                                zero_stuffed[2 * i] = buf24[i] * 2.0f;
                            }
                            for (size_t i = 0; i < chunk_48k; ++i) {
                                ptrdiff_t center = static_cast<ptrdiff_t>(i) - kFirRadius;
                                float acc = 0.0f;
                                for (int k = 0; k < kFirLen; ++k) {
                                    acc += fir_taps[k] * sample_at(interp_hist, zero_stuffed, center + k - kFirRadius);
                                }
                                conv48[i] = std::clamp(acc, -0.98f, 0.98f);
                            }
                            std::copy(zero_stuffed.end() - static_cast<ptrdiff_t>(interp_hist.size()), zero_stuffed.end(), interp_hist.begin());
                            sent_ok = true;
                        }
                    }
                }
                if (!sent_ok) {
                    closesocket(sock);
                    sock = INVALID_SOCKET;
                }
            }
            if (!sent_ok) {
                conv48 = pre48;
            }
            playback_ring_.push(conv48.data(), chunk_48k);
        }

        // Apply mirror of post-VC rack to recorded converted buffer + rolling output analyzer
        std::vector<float> rec_chunk = conv48;
        if (!cur_p.bypass) {
            rec_post_rack.process_post_vc(rec_chunk.data(), rec_chunk.size());
        }
        {
            std::lock_guard<std::mutex> rl(live_record_mutex_);
            live_converted_record_.insert(live_converted_record_.end(), rec_chunk.begin(), rec_chunk.end());
        }
        rolling_out.insert(rolling_out.end(), rec_chunk.begin(), rec_chunk.end());
        if (rolling_out.size() > analysis_window) {
            rolling_out.erase(rolling_out.begin(), rolling_out.begin() + static_cast<ptrdiff_t>(rolling_out.size() - analysis_window));
        }

        samples_since_analysis += chunk_48k;
        if (samples_since_analysis >= analysis_interval && rolling_in.size() >= static_cast<size_t>(kEngineSampleRate * 0.8)) {
            samples_since_analysis = 0;
            InputProfile in_p = rolling_analyzer.analyze(rolling_in, kEngineSampleRate);
            InputProfile out_p = rolling_analyzer.analyze(rolling_out, kEngineSampleRate);
            if (in_p.voiced_fraction >= 0.08 && in_p.median_f0_hz > 50.0) {
                std::lock_guard<std::mutex> lk(live_meta_mutex_);
                live_input_profile_ = in_p;
                live_output_profile_ = (out_p.median_f0_hz > 50.0) ? out_p : in_p;
                live_profile_seq_.fetch_add(1, std::memory_order_release);
            }
        }

        auto t1 = std::chrono::steady_clock::now();
        double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        live_latency_ms_.store(ms, std::memory_order_relaxed);
    }

    if (sock != INVALID_SOCKET) closesocket(sock);
    if (wsa_init) WSACleanup();
}

bool AudioHost::start_live_mic(
    const std::string& capture_device_id_hex,
    const std::string& playback_device_id_hex,
    uint16_t worker_pcm_port,
    bool loopback_test_mode
) {
    stop_live_mic();
    stop_playback_device();
    capture_ring_.clear();
    playback_ring_.clear();
    {
        std::lock_guard<std::mutex> rl(live_record_mutex_);
        live_dry_record_.clear();
        live_converted_record_.clear();
    }
    {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        last_error_.clear();
        live_input_profile_ = InputProfile{};
        live_output_profile_ = InputProfile{};
    }
    live_profile_seq_.store(0, std::memory_order_release);
    live_captured_frames_.store(0, std::memory_order_relaxed);
    live_nonzero_frames_.store(0, std::memory_order_relaxed);
    underrun_count_.store(0, std::memory_order_relaxed);
    live_was_underrun_ = false;
    live_last_sample_ = 0.0f;

    // Separate Capture & Playback WASAPI streams so cross-device combos (e.g., AirPods + Speakers) work reliably
    ma_device_config cap_cfg = ma_device_config_init(ma_device_type_capture);
    cap_cfg.capture.format = ma_format_f32;
    cap_cfg.capture.channels = 1;
    cap_cfg.sampleRate = static_cast<ma_uint32>(kEngineSampleRate);
    cap_cfg.periodSizeInFrames = static_cast<ma_uint32>(kBlockFrames);
    cap_cfg.dataCallback = live_capture_callback;
    cap_cfg.pUserData = this;

    ma_device_id cap_id{};
    if (!capture_device_id_hex.empty() && hex_to_device_id(capture_device_id_hex, cap_id)) {
        cap_cfg.capture.pDeviceID = &cap_id;
    }

    if (ma_device_init(nullptr, &cap_cfg, &live_capture_device_) != MA_SUCCESS) {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        last_error_ = "Failed to initialize selected input microphone (check connection or sample rate)";
        return false;
    }
    live_capture_init_ = true;

    ma_device_config pb_cfg = ma_device_config_init(ma_device_type_playback);
    pb_cfg.playback.format = ma_format_f32;
    pb_cfg.playback.channels = 1;
    pb_cfg.sampleRate = static_cast<ma_uint32>(kEngineSampleRate);
    pb_cfg.periodSizeInFrames = static_cast<ma_uint32>(kBlockFrames);
    pb_cfg.dataCallback = live_playback_callback;
    pb_cfg.pUserData = this;

    ma_device_id pb_id{};
    if (!playback_device_id_hex.empty() && hex_to_device_id(playback_device_id_hex, pb_id)) {
        pb_cfg.playback.pDeviceID = &pb_id;
    }

    if (ma_device_init(nullptr, &pb_cfg, &live_playback_device_) != MA_SUCCESS) {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        last_error_ = "Failed to initialize selected output speaker / virtual mic";
        stop_live_mic();
        return false;
    }
    live_playback_init_ = true;

    bridge_stop_.store(false, std::memory_order_release);
    bridge_thread_ = std::thread(&AudioHost::worker_bridge_loop, this, worker_pcm_port, loopback_test_mode);

    if (ma_device_start(&live_capture_device_) != MA_SUCCESS) {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        last_error_ = "Failed to start capture stream on selected microphone";
        stop_live_mic();
        return false;
    }
    if (ma_device_start(&live_playback_device_) != MA_SUCCESS) {
        std::lock_guard<std::mutex> lk(live_meta_mutex_);
        last_error_ = "Failed to start playback stream on selected speaker / AirPods";
        stop_live_mic();
        return false;
    }
    live_mic_active_.store(true, std::memory_order_release);
    return true;
}

void AudioHost::stop_live_mic() {
    live_mic_active_.store(false, std::memory_order_release);
    bridge_stop_.store(true, std::memory_order_release);
    if (live_capture_init_) {
        ma_device_uninit(&live_capture_device_);
        live_capture_init_ = false;
    }
    if (live_playback_init_) {
        ma_device_uninit(&live_playback_device_);
        live_playback_init_ = false;
    }
    if (bridge_thread_.joinable()) {
        bridge_thread_.join();
    }

    std::vector<float> dry_rec;
    std::vector<float> conv_rec;
    {
        std::lock_guard<std::mutex> rl(live_record_mutex_);
        dry_rec = std::move(live_dry_record_);
        conv_rec = std::move(live_converted_record_);
    }

    if (!dry_rec.empty()) {
        InputAnalyzer analyzer;
        InputProfile in_p = analyzer.analyze(dry_rec, kEngineSampleRate);
        std::vector<float> final_conv = conv_rec.empty() ? dry_rec : std::move(conv_rec);
        InputProfile out_p = analyzer.analyze(final_conv, kEngineSampleRate);
        {
            std::lock_guard<std::mutex> lk(live_meta_mutex_);
            live_input_profile_ = in_p;
            live_output_profile_ = out_p;
            clip_output_profile_ = out_p;
        }
        {
            std::lock_guard<std::mutex> lock(clip_mutex_);
            dry_samples_ = std::move(dry_rec);
            converted_samples_ = std::move(final_conv);
            playing_.store(false, std::memory_order_relaxed);
            play_cursor_.store(0, std::memory_order_relaxed);
            loop_start_frame_.store(0, std::memory_order_relaxed);
            loop_end_frame_.store(converted_samples_.size(), std::memory_order_relaxed);
            if (clip_speed_stretcher_) clip_speed_stretcher_->reset();
        }
    }
}

std::vector<float> AudioHost::render_processed_clip(const std::string& source_kind) {
    std::vector<float> src;
    RackParams p;
    {
        std::lock_guard<std::mutex> lock(clip_mutex_);
        p = get_params();
        if (source_kind == "dry") {
            src = !dry_samples_.empty() ? dry_samples_ : converted_samples_;
            return src;
        }
        src = !converted_samples_.empty() ? converted_samples_ : dry_samples_;
    }
    if (src.empty()) return {};
    p.bypass = false; // Exported converted output always renders Tone FX even if previewing A/B Dry

    // Apply clip speed adjustment cleanly offline via Rubber Band if != 1.0x
    if (std::abs(p.speed_rate - 1.0f) > 0.01f) {
        using RB = RubberBand::RubberBandStretcher;
        RB stretcher(
            static_cast<size_t>(kEngineSampleRate),
            1,
            RB::OptionProcessOffline | RB::OptionPitchHighQuality | RB::OptionFormantPreserved | RB::OptionEngineFiner
        );
        double time_ratio = 1.0 / std::clamp(static_cast<double>(p.speed_rate), 0.5, 2.0);
        stretcher.setTimeRatio(time_ratio);

        std::vector<float> stretched;
        const size_t blk = 1024;
        for (size_t pos = 0; pos < src.size(); pos += blk) {
            size_t len = std::min(blk, src.size() - pos);
            const float* in_ptr = src.data() + pos;
            stretcher.study(&in_ptr, len, (pos + len) >= src.size());
        }
        for (size_t pos = 0; pos < src.size(); pos += blk) {
            size_t len = std::min(blk, src.size() - pos);
            const float* in_ptr = src.data() + pos;
            stretcher.process(&in_ptr, len, (pos + len) >= src.size());
            int avail = stretcher.available();
            if (avail > 0) {
                std::vector<float> tmp(static_cast<size_t>(avail));
                float* out_ptr = tmp.data();
                stretcher.retrieve(&out_ptr, static_cast<size_t>(avail));
                stretched.insert(stretched.end(), tmp.begin(), tmp.end());
            }
        }
        int rem = stretcher.available();
        while (rem > 0) {
            std::vector<float> tmp(static_cast<size_t>(rem));
            float* out_ptr = tmp.data();
            stretcher.retrieve(&out_ptr, static_cast<size_t>(rem));
            stretched.insert(stretched.end(), tmp.begin(), tmp.end());
            rem = stretcher.available();
        }
        if (!stretched.empty()) {
            src = std::move(stretched);
        }
    }

    DspRack offline_rack;
    offline_rack.prepare(kEngineSampleRate, kBlockFrames);
    offline_rack.set_params(p);
    // Warm smoothing convergence on a few silent samples? Better: process block by block
    for (size_t pos = 0; pos < src.size(); pos += kBlockFrames) {
        size_t len = std::min(kBlockFrames, src.size() - pos);
        offline_rack.process_post_vc(src.data() + pos, len);
    }
    return src;
}

bool AudioHost::export_audio(const std::string& output_path, const std::string& format, std::string* err_out, const std::string& source_kind) {
    std::vector<float> rendered = render_processed_clip(source_kind);
    if (rendered.empty()) {
        if (err_out) *err_out = "No audio loaded to export";
        return false;
    }

    std::filesystem::path out_p(output_path);
    if (out_p.has_parent_path()) {
        std::error_code ec;
        std::filesystem::create_directories(out_p.parent_path(), ec);
    }

    if (format == "mp3") {
        return encode_mp3_media_foundation(output_path, rendered, err_out);
    }

    // Default lossless PCM_16 WAV via miniaudio encoder
    ma_encoder_config cfg = ma_encoder_config_init(ma_encoding_format_wav, ma_format_s16, 1, static_cast<ma_uint32>(kEngineSampleRate));
    ma_encoder enc;
    if (ma_encoder_init_file(output_path.c_str(), &cfg, &enc) != MA_SUCCESS) {
        if (err_out) *err_out = "Failed to initialize WAV encoder";
        return false;
    }

    std::vector<int16_t> pcm(rendered.size());
    for (size_t i = 0; i < rendered.size(); ++i) {
        float v = std::clamp(rendered[i], -1.0f, 1.0f);
        pcm[i] = static_cast<int16_t>(std::lrint(v * 32767.0f));
    }
    ma_uint64 written = 0;
    ma_result rc = ma_encoder_write_pcm_frames(&enc, pcm.data(), pcm.size(), &written);
    ma_encoder_uninit(&enc);
    if (rc != MA_SUCCESS || written != pcm.size()) {
        if (err_out) *err_out = "WAV write incomplete";
        return false;
    }
    return true;
}

} // namespace voicer
