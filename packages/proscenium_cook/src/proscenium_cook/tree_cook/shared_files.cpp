#include "shared_files.h"

#include <pxr/base/tf/fileUtils.h>
#include <pxr/base/tf/pathUtils.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/pxr.h>

#if defined(__APPLE__)
#include <unistd.h>
#endif

#include <map>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Whether the file system holding directory, which exists, ignores case: macOS's and Windows' defaults do.
bool IgnoresCase(const std::string& directory) {
#if defined(_WIN32)
  static_cast<void>(directory);
  return true;
#elif defined(__APPLE__)
  return pathconf(directory.c_str(), _PC_CASE_SENSITIVE) == 0;
#else
  static_cast<void>(directory);
  return false;
#endif
}

}  // namespace

std::string FileKey(const std::string& written) {
  std::string identifier = TfIsRelativePath(written) ? TfNormPath(TfAbsPath(written)) : written;
  std::string directory = TfNormPath(TfGetPathName(identifier));
  while (!TfIsDir(directory, /*resolveSymlinks=*/true)) {
    const std::string parent = TfNormPath(TfGetPathName(directory));
    if (parent == directory) return identifier;
    directory = parent;
  }
  if (!TfStringStartsWith(identifier, directory)) return identifier;
  const std::string key = TfNormPath(TfRealPath(directory)) + identifier.substr(directory.size());
  return IgnoresCase(directory) ? TfStringToLowerAscii(key) : key;
}

void ReportSharedFiles(const TreeNodes& tree, const std::vector<FileUse>& uses, CookDiagnostics& diagnostics) {
  // Every use, grouped by FileKey, so each spelling of one file lands in one group.
  std::map<std::string, std::vector<FileUse>> usesByFile;
  for (const FileUse& use : uses) {
    if (!use.file.identifier.empty()) usesByFile[FileKey(use.file.identifier)].push_back(use);
  }
  for (const auto& [key, group] : usesByFile) {
    for (const FileUse& use : group) {
      std::vector<std::string> savers;   // the other begins saving to this file
      std::vector<std::string> readers;  // the tasks reading it, listed only in a begin's error
      for (const FileUse& other : group) {
        if (other.node == use.node) continue;
        if (other.saves || use.saves)
          (other.saves ? savers : readers).push_back("\"" + tree.nodes[other.node].id + "\"");
      }
      if (savers.empty() && readers.empty()) continue;  // a reader in a group of readers only
      // Such as: "/x/own.usda" is also the file of "A" and read by "B".
      std::vector<std::string> clauses;
      if (!savers.empty()) clauses.push_back("the file of " + TfStringJoin(savers, ", "));
      if (!readers.empty()) clauses.push_back("read by " + TfStringJoin(readers, ", "));
      const TreeNode& node = tree.nodes[use.node];
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kSharedFile,
                          "\"" + use.file.identifier + "\" is also " + TfStringJoin(clauses, " and ") +
                              "; a zone's file is its own, which no other node saves to or reads",
                          node.spec->GetPath().AppendProperty(use.file.attributeName));
    }
  }
}

}  // namespace proscenium
