// The audio side: what comes in goes out, bit for bit; the state Live saves.
#include "doctest.h"

#include <cstring>
#include <vector>

#include "base/source/fstreamer.h"
#include "ids.h"
#include "processor.h"
#include "public.sdk/source/common/memorystream.h"
#include "public.sdk/source/vst/hosting/hostclasses.h"
#include "public.sdk/source/vst/hosting/processdata.h"
#include "pluginterfaces/vst/ivstaudioprocessor.h"

using namespace Steinberg;
using namespace Steinberg::Vst;

namespace {
template <typename T>
void passThrough(int32 sampleSize, SpeakerArrangement arr, int32 channels, int32 frames)
{
    dcm::Processor p;
    HostApplication host;
    REQUIRE(p.initialize(&host) == kResultOk);
    SpeakerArrangement in = arr, out = arr;
    REQUIRE(p.setBusArrangements(&in, 1, &out, 1) == kResultTrue);
    ProcessSetup setup{kRealtime, sampleSize, frames, 48000.0};
    REQUIRE(p.canProcessSampleSize(sampleSize) == kResultTrue);
    REQUIRE(p.setupProcessing(setup) == kResultOk);
    REQUIRE(p.setActive(true) == kResultOk);

    std::vector<std::vector<T>> inBufs(channels, std::vector<T>(frames)), outBufs(channels, std::vector<T>(frames, T(9)));
    std::vector<T*> inPtrs, outPtrs;
    for (int32 c = 0; c < channels; ++c) {
        for (int32 i = 0; i < frames; ++i)
            inBufs[c][i] = T((c + 1) * 0.001 * (i % 97) - 0.04);
        inPtrs.push_back(inBufs[c].data());
        outPtrs.push_back(outBufs[c].data());
    }
    AudioBusBuffers inBus{}, outBus{};
    inBus.numChannels = outBus.numChannels = channels;
    if constexpr (sizeof(T) == 8) {
        inBus.channelBuffers64 = inPtrs.data();
        outBus.channelBuffers64 = outPtrs.data();
    } else {
        inBus.channelBuffers32 = inPtrs.data();
        outBus.channelBuffers32 = outPtrs.data();
    }
    inBus.silenceFlags = 0;
    ProcessData d{};
    d.processMode = kRealtime;
    d.symbolicSampleSize = sampleSize;
    d.numSamples = frames;
    d.numInputs = d.numOutputs = 1;
    d.inputs = &inBus;
    d.outputs = &outBus;
    CHECK(p.process(d) == kResultOk);
    for (int32 c = 0; c < channels; ++c)
        CHECK(std::memcmp(inBufs[c].data(), outBufs[c].data(), frames * sizeof(T)) == 0);
    // In place (the host's buffers the same): left as it is.
    for (int32 c = 0; c < channels; ++c)
        outPtrs[c] = inPtrs[c];
    CHECK(p.process(d) == kResultOk);
    p.setActive(false);
    p.terminate();
}
} // namespace

TEST_CASE("audio passes through untouched")
{
    for (int32 frames : {1, 64, 512, 4096}) {
        passThrough<float>(kSample32, SpeakerArr::kStereo, 2, frames);
        passThrough<float>(kSample32, SpeakerArr::kMono, 1, frames);
        passThrough<double>(kSample64, SpeakerArr::kStereo, 2, frames);
    }
}

TEST_CASE("buses: mono or stereo, the same in and out; no latency")
{
    dcm::Processor p;
    HostApplication host;
    p.initialize(&host);
    SpeakerArrangement stereo = SpeakerArr::kStereo, mono = SpeakerArr::kMono, surround = SpeakerArr::k51;
    CHECK(p.setBusArrangements(&mono, 1, &stereo, 1) == kResultFalse);
    CHECK(p.setBusArrangements(&surround, 1, &surround, 1) == kResultFalse);
    CHECK(p.getLatencySamples() == 0);
    CHECK(p.getTailSamples() == 0);
    p.terminate();
}

TEST_CASE("the project goes in the state Live saves, and comes back")
{
    dcm::Processor p;
    HostApplication host;
    p.initialize(&host);
    // The window tells the processor (as Controller::setProject does).
    HostMessage msg;
    msg.setMessageID(dcm::kProjectMessage);
    std::string folder = "/Users/yi/Music/Song Project";
    msg.getAttributes()->setBinary(dcm::kProjectAttr, folder.data(), static_cast<uint32>(folder.size()));
    CHECK(p.notify(&msg) == kResultOk);
    CHECK(p.state().project == folder);

    MemoryStream saved;
    REQUIRE(p.getState(&saved) == kResultOk);
    saved.seek(0, IBStream::kIBSeekSet, nullptr);
    dcm::Processor q;
    q.initialize(&host);
    CHECK(q.setState(&saved) == kResultOk);
    CHECK(q.state().project == folder);

    MemoryStream junk;
    junk.write(const_cast<char*>("junk"), 4, nullptr);
    junk.seek(0, IBStream::kIBSeekSet, nullptr);
    CHECK(q.setState(&junk) == kResultOk); // (an unreadable save: no project, no failure)
    CHECK(q.state().project.empty());
    p.terminate();
    q.terminate();
}
