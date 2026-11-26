// The Python bindings of each schema translator's content table, which the planner's module registers through the
// registry, so its own bindings name no translator.
#pragma once

#include <pxr/pxr.h>

#include <pxr/external/boost/python.hpp>

#include "../plan_view.h"

namespace proscenium {

// Registers each translator's content types, and adds to `plan` the properties that read each translator's table.
void WrapTranslatorContents(PXR_BOOST_NAMESPACE::python::class_<PlanView>& plan);

}  // namespace proscenium
