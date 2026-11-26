// Python's handle on an immutable plan, which keeps it alive, and how the bindings visit the positions Python asks for
// in it; the bindings of the plan and of each translator's content table share both.
#pragma once

#include <pxr/pxr.h>

#include <cstddef>
#include <pxr/external/boost/python/object.hpp>
#include <pxr/external/boost/python/stl_iterator.hpp>
#include <stdexcept>

#include "plan.h"

namespace proscenium {

struct PlanView {
  PlanPtr data;
};

// Calls `visit` with each position `indices` names, in its order, as it reads it, so a reader takes one pass and holds
// no copy of them. Throws std::out_of_range, which Python receives as IndexError, at the first one negative or not
// below `size`, after visiting those before it.
template <class Visit>
void ForEachPosition(const PXR_BOOST_NAMESPACE::python::object& indices, std::size_t size, const Visit& visit) {
  for (PXR_BOOST_NAMESPACE::python::stl_input_iterator<long long> index(indices), end; index != end; ++index) {
    const long long position = *index;
    if (position < 0 || static_cast<unsigned long long>(position) >= size)
      throw std::out_of_range("A position outside the plan's elements");
    visit(static_cast<std::size_t>(position));
  }
}

}  // namespace proscenium
