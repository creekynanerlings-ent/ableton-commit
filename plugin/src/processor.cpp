#include "processor.h"

#include <algorithm>
#include <cstring>

#include "ids.h"
#include "pluginterfaces/base/ibstream.h"
#include "pluginterfaces/vst/ivstprocesscontext.h"

using namespace Steinberg;
using namespace Steinberg::Vst;

namespace acm {

Processor::Processor() { setControllerClass(kControllerUID); }

tresult PLUGIN_API Processor::initialize(FUnknown* context)
{
    tresult r = AudioEffect::initialize(context);
    if (r != kResultOk)
        return r;
    addAudioInput(STR16("Input"), SpeakerArr::kStereo);
    addAudioOutput(STR16("Output"), SpeakerArr::kStereo);
    return kResultOk;
}

tresult PLUGIN_API Processor::setBusArrangements(SpeakerArrangement* inputs, int32 numIns, SpeakerArrangement* outputs,
                                                 int32 numOuts)
{
    // Mono or stereo, the same in and out.
    if (numIns == 1 && numOuts == 1 && inputs[0] == outputs[0] &&
        (inputs[0] == SpeakerArr::kMono || inputs[0] == SpeakerArr::kStereo))
        return AudioEffect::setBusArrangements(inputs, numIns, outputs, numOuts);
    return kResultFalse;
}

tresult PLUGIN_API Processor::canProcessSampleSize(int32 size)
{
    return (size == kSample32 || size == kSample64) ? kResultTrue : kResultFalse;
}

tresult PLUGIN_API Processor::process(ProcessData& data)
{
    if (data.numInputs == 0 || data.numOutputs == 0 || data.numSamples <= 0)
        return kResultOk;
    AudioBusBuffers& in = data.inputs[0];
    AudioBusBuffers& out = data.outputs[0];
    int32 channels = std::min(in.numChannels, out.numChannels);
    size_t bytes = static_cast<size_t>(data.numSamples) *
                   (data.symbolicSampleSize == kSample64 ? sizeof(Sample64) : sizeof(Sample32));
    for (int32 c = 0; c < channels; ++c) {
        void* src = data.symbolicSampleSize == kSample64 ? static_cast<void*>(in.channelBuffers64[c])
                                                         : static_cast<void*>(in.channelBuffers32[c]);
        void* dst = data.symbolicSampleSize == kSample64 ? static_cast<void*>(out.channelBuffers64[c])
                                                         : static_cast<void*>(out.channelBuffers32[c]);
        if (src && dst && src != dst)
            std::memmove(dst, src, bytes);
    }
    for (int32 c = channels; c < out.numChannels; ++c) { // (more outputs than inputs: silence)
        void* dst = data.symbolicSampleSize == kSample64 ? static_cast<void*>(out.channelBuffers64[c])
                                                         : static_cast<void*>(out.channelBuffers32[c]);
        if (dst)
            std::memset(dst, 0, bytes);
    }
    out.silenceFlags = in.silenceFlags;
    return kResultOk;
}

State Processor::state() const
{
    std::lock_guard<std::mutex> lock(mutex);
    return saved;
}

tresult PLUGIN_API Processor::setState(IBStream* stream)
{
    auto s = decodeState(readStream(stream));
    std::lock_guard<std::mutex> lock(mutex);
    saved = s ? *s : State{};
    return kResultOk;
}

tresult PLUGIN_API Processor::getState(IBStream* stream)
{
    return writeStream(stream, encodeState(state())) ? kResultOk : kResultFalse;
}

tresult PLUGIN_API Processor::notify(IMessage* message)
{
    if (message && std::strcmp(message->getMessageID(), kProjectMessage) == 0) {
        const void* data = nullptr;
        uint32 size = 0;
        if (message->getAttributes()->getBinary(kProjectAttr, data, size) == kResultOk) {
            std::lock_guard<std::mutex> lock(mutex);
            saved.project.assign(static_cast<const char*>(data), size);
        }
        return kResultOk;
    }
    return AudioEffect::notify(message);
}

std::string readStream(IBStream* s)
{
    std::string out;
    if (!s)
        return out;
    char buf[4096];
    for (;;) {
        int32 got = 0;
        if (s->read(buf, sizeof buf, &got) != kResultOk || got <= 0)
            break;
        out.append(buf, static_cast<size_t>(got));
        if (out.size() > (1u << 20)) // (a state is a few hundred bytes)
            break;
    }
    return out;
}

bool writeStream(IBStream* s, const std::string& bytes)
{
    if (!s)
        return false;
    int32 written = 0;
    return s->write(const_cast<char*>(bytes.data()), static_cast<int32>(bytes.size()), &written) == kResultOk &&
           written == static_cast<int32>(bytes.size());
}

} // namespace acm
