// The plug-in's factory: one audio effect (Fx) with its controller.
#include "controller.h"
#include "ids.h"
#include "processor.h"
#include "public.sdk/source/main/pluginfactory.h"

#ifndef ACM_VERSION
#error "ACM_VERSION comes from CMake (src/abletoncommit/__init__.py)"
#endif

using namespace Steinberg;
using namespace Steinberg::Vst;

BEGIN_FACTORY_DEF(acm::kVendor, acm::kUrl, acm::kEmail)

DEF_CLASS2(INLINE_UID_FROM_FUID(acm::kProcessorUID), PClassInfo::kManyInstances, kVstAudioEffectClass,
           acm::kPluginName, Vst::kDistributable, PlugType::kFxTools, ACM_VERSION, kVstVersionString,
           acm::Processor::createInstance)

DEF_CLASS2(INLINE_UID_FROM_FUID(acm::kControllerUID), PClassInfo::kManyInstances, kVstComponentControllerClass,
           "Ableton Commit Controller", 0, "", ACM_VERSION, kVstVersionString, acm::Controller::createInstance)

END_FACTORY
