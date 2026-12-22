// The plug-in's class ids and names. Never change the ids: Live saves them
// in sets to find the plug-in again.
#pragma once

#include "pluginterfaces/base/funknown.h"

namespace dcm {

static const Steinberg::FUID kProcessorUID(0x2D800960, 0x4E8E4FF9, 0x8631A155, 0x2D6008FE);
static const Steinberg::FUID kControllerUID(0x064CEF7C, 0x69C84BFF, 0xB18F8EAD, 0x47A976C8);

constexpr const char* kPluginName = "DAW Commit";
constexpr const char* kVendor = "Creeky Nanerlings Productions";
constexpr const char* kUrl = "https://github.com/creekynanerlings-ent/daw-commit";
constexpr const char* kEmail = "";

// Messages from the controller (the window) to the processor (which Live
// asks for the state to save in the set).
constexpr const char* kProjectMessage = "dcm.project";
constexpr const char* kProjectAttr = "path";

} // namespace dcm
