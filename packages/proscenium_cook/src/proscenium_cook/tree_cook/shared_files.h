// The check that a zone's file is its own (docs/phase3/node-tree.md "Writing"): no other zone saves to it and no task
// reads it, however each node spells it.
#pragma once

#include <cstddef>
#include <string>
#include <vector>

#include "cook_diagnostics.h"
#include "node_roles.h"
#include "tree_reading.h"

namespace proscenium {

// One node's use of a file: a begin saving its zone's layer there, or a task reading it.
struct FileUse {
  std::size_t node;  // its index in the tree
  NodeFile file;
  bool saves;  // a zone's begin, rather than a task that reads the file
};

// The key files compare by, the same for each spelling of one file. A relative identifier, such as a Layer from File's
// own.usda, is made absolute against the working directory, where the resolver finds it and where a zone's file of that
// spelling is saved, and normalized as the resolver's own identifiers are, so on Windows it has forward slashes where
// TfAbsPath gives backslashes. A file system path's deepest existing directory is then resolved through its symlinks,
// and on a file system that ignores case the path is folded to lowercase, so //Shared.usda and //shared.usda are one
// file on macOS's and Windows' defaults. The folding is ASCII only, so two spellings of one file that differ in
// a non-ASCII letter's case, or in Unicode normalization, still compare apart.
std::string FileKey(const std::string& written);

// Reports each file that two zones save to, or that a zone saves to and a task reads, as an error (shared-file) on
// each of those nodes, naming the others it conflicts with: a begin conflicts with every other use of its file, and a
// reader only with the begins, since two tasks may read one file. A use that names no file is ignored.
void ReportSharedFiles(const TreeNodes& tree, const std::vector<FileUse>& uses, CookDiagnostics& diagnostics);

}  // namespace proscenium
