#include "miniaudio.h"
#include "rubberband/RubberBandStretcher.h"
#include <string>
#include <vector>

namespace voicer {

struct AudioDeviceInfo {
    std::string id_hex;
    std::string name;
    bool is_default = false;
    std::string kind; // "capture" | "playback"
};

static std::string bytes_to_hex(const void* data, size_t len) {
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

std::vector<AudioDeviceInfo> enumerate_audio_devices() {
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

std::string rubberband_version_str() {
    return RUBBERBAND_VERSION;
}

} // namespace voicer
