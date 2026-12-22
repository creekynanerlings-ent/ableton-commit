// The plug-in's factory: one audio effect (Fx) with its controller.
#include "controller.h"
#include "ids.h"
#include "processor.h"
#include "public.sdk/source/main/pluginfactory.h"

#ifndef DCM_VERSION
#error "DCM_VERSION comes from CMake (src/dawcommit/__init__.py)"
#endif

using namespace Steinberg;
using namespace Steinberg::Vst;

BEGIN_FACTORY_DEF(dcm::kVendor, dcm::kUrl, dcm::kEmail)

DEF_CLASS2(INLINE_UID_FROM_FUID(dcm::kProcessorUID), PClassInfo::kManyInstances, kVstAudioEffectClass,
           dcm::kPluginName, Vst::kDistributable, PlugType::kFxTools, DCM_VERSION, kVstVersionString,
           dcm::Processor::createInstance)

DEF_CLASS2(INLINE_UID_FROM_FUID(dcm::kControllerUID), PClassInfo::kManyInstances, kVstComponentControllerClass,
           "DAW Commit Controller", 0, "", DCM_VERSION, kVstVersionString, dcm::Controller::createInstance)

END_FACTORY
