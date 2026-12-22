#include "controller.h"

#include "editor.h"
#include "ids.h"
#include "pluginterfaces/vst/ivsteditcontroller.h"
#include "pluginterfaces/vst/ivstmessage.h"
#include "processor.h"
#include "state.h"

using namespace Steinberg;
using namespace Steinberg::Vst;

namespace dcm {

tresult PLUGIN_API Controller::setComponentState(IBStream* stream)
{
    auto s = decodeState(readStream(stream));
    projectFolder = s ? s->project : std::string();
    return kResultOk;
}

IPlugView* PLUGIN_API Controller::createView(FIDString name)
{
    if (name && std::string(name) == ViewType::kEditor)
        return new Editor(this);
    return nullptr;
}

void Controller::setProject(const std::string& folder)
{
    if (folder == projectFolder)
        return;
    projectFolder = folder;
    if (IPtr<IMessage> msg = owned(allocateMessage())) {
        msg->setMessageID(kProjectMessage);
        msg->getAttributes()->setBinary(kProjectAttr, folder.data(), static_cast<uint32>(folder.size()));
        sendMessage(msg);
    }
    // The set has changed: Live asks to save it.
    if (componentHandler) {
        FUnknownPtr<IComponentHandler2> h2(componentHandler);
        if (h2)
            h2->setDirty(true);
    }
}

} // namespace dcm
