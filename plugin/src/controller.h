// The window's side: makes the editor (the app's page in a web view), and
// keeps the project folder, which it passes to the processor for Live to
// save with the set.
#pragma once

#include <string>

#include "public.sdk/source/vst/vsteditcontroller.h"

namespace dcm {

class Controller : public Steinberg::Vst::EditController {
public:
    static Steinberg::FUnknown* createInstance(void*)
    {
        return static_cast<Steinberg::Vst::IEditController*>(new Controller);
    }

    Steinberg::tresult PLUGIN_API setComponentState(Steinberg::IBStream* state) SMTG_OVERRIDE;
    Steinberg::IPlugView* PLUGIN_API createView(Steinberg::FIDString name) SMTG_OVERRIDE;

    const std::string& project() const { return projectFolder; }

    /// The page chose a project: remember it, tell the processor, and tell
    /// Live the set has changed (so it is saved with it).
    void setProject(const std::string& folder);

private:
    std::string projectFolder;
};

} // namespace dcm
