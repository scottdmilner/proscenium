#include "translator_bindings.h"

#include <pxr/base/tf/token.h>

#include <cstddef>
#include <tuple>
#include <vector>

#include "translator_contents.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace bp = pxr_boost::python;

namespace proscenium {

void WrapTranslatorContents(bp::class_<PlanView>& plan) {
  // Arrays cross as copy-on-write copies, sharing the plan's storage. Points cross as Hydra's Vec3f array, a 2-D
  // buffer, which Python views flat for Blender's foreach_set.
  bp::class_<MeshContent>("MeshContent", bp::no_init)
      .add_property(
          "representative_source_path", +[](const MeshContent& c) { return c.representativeSourcePath.GetString(); })
      .add_property(
          "extent", +[](const MeshContent& c) { return c.extent; })
      .add_property(
          "points", +[](const MeshContent& c) { return c.points; })
      .add_property(
          "face_offsets", +[](const MeshContent& c) { return c.faceOffsets; })
      .add_property(
          "corner_points", +[](const MeshContent& c) { return c.cornerPoints; })
      .add_property(
          "hole_faces", +[](const MeshContent& c) { return c.holeFaces; })
      .add_property(
          "material_slot_subsets",
          +[](const MeshContent& c) {
            bp::list names;
            for (const TfToken& name : c.materialSlotSubsets) names.append(name.GetString());
            return bp::tuple(names);
          })
      .add_property(
          "face_material_slots", +[](const MeshContent& c) { return c.faceMaterialSlots; })
      .add_property(
          "subdivision_type", +[](const MeshContent& c) { return c.subdivisionType.GetString(); })
      .add_property(
          "boundary_smooth", +[](const MeshContent& c) { return c.boundarySmooth.GetString(); })
      .add_property(
          "uv_smooth", +[](const MeshContent& c) { return c.uvSmooth.GetString(); })
      .add_property(
          "smooth_faces", +[](const MeshContent& c) { return c.smoothFaces; })
      .add_property(
          "edge_points", +[](const MeshContent& c) { return c.edgePoints; })
      .add_property(
          "corner_edges", +[](const MeshContent& c) { return c.cornerEdges; })
      .add_property(
          "edge_creases", +[](const MeshContent& c) { return c.edgeCreases; })
      .add_property(
          "point_creases", +[](const MeshContent& c) { return c.pointCreases; })
      .add_property(
          "double_sided", +[](const MeshContent& c) { return c.doubleSided; })
      .add_property("content_key", +[](const MeshContent& c) { return c.contentKey; });
  plan.add_property(
          "mesh_contents",
          +[](const PlanView& p) {
            bp::list items;
            for (const MeshContent& content : std::get<MeshContents>(p.data->contents->tables).contents)
              items.append(content);
            return bp::tuple(items);
          })
      .def(
          "mesh_contents_at",
          +[](const PlanView& p, const bp::object& indices) {
            // Throws std::out_of_range for a position negative or past the end.
            const std::vector<MeshContent>& contents = std::get<MeshContents>(p.data->contents->tables).contents;
            bp::list items;
            ForEachPosition(indices, contents.size(), [&](std::size_t index) { items.append(contents[index]); });
            return bp::tuple(items);
          },
          bp::arg("content_indices"))
      .add_property(
          "placeholder_bounds",
          +[](const PlanView& p) { return std::get<PlaceholderContents>(p.data->contents->tables).bounds; });
}

}  // namespace proscenium
