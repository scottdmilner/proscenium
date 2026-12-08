// C++ comments for tests/bpy_free/test_wrap_cpp_comments.py, which runs tools/wrap_cpp_comments.py on a copy, under a
// .clang-format of 120 columns. Each paragraph is either prose the tool refills, which says "refilled", or lines it
// keeps as they are, which say "left alone". This paragraph is filled already, so its lines stay as they are.
//
// A paragraph left ragged by an edit, which is refilled, since
// its first lines end short
// of the limit mid-sentence, so the tool joins them up to the limit of 120 columns.
//
// A paragraph with a line too long for 120 columns, refilled, which clang-format alone would carry into the paragraph below it.
// Its second line.
// A sentence that ends short of the limit, where the next word would have fit, is left alone.
// So is this paragraph, which follows it without a blank line.
//
// A list, whose introduction ends in a colon, so its items stay apart from it, left alone:
// - The first item, refilled, whose continuation line
//   keeps its hanging indent.
// - The second item, left alone.
//
// An example, indented further than its paragraph, left alone:
//     uv run python tools/wrap_cpp_comments.py --changed
//     packages/proscenium_cook/src/proscenium_cook/tree_cook/graph.cpp

#include <string>

namespace {

// clang-format off
// Between clang-format off and on, left alone:
// a short line,
// and another.
// clang-format on

#define TWICE(x) \
  ((x) + (x))  // in a macro's continued line, left alone though its trailing comment runs past the limit of 120 columns

// A ragged paragraph, refilled, though the pragma
// below it stays on its line, as it applies to the next line.
// NOLINTNEXTLINE(readability-function-size): a pragma comment, left alone.
int Example(int value) {
  // An indented paragraph, refilled, left
  // ragged
  // at the function body's indent.
  const std::string url = "https://example.com//not-a-comment";  // a trailing comment, refilled above its line since it runs past the limit
  const std::string raw = R"(a raw string's // is no comment either, left alone)";
  const int million = 1'000'000;  // NOLINT(readability-magic-numbers): a trailing pragma, left alone on its line
  return value + static_cast<int>(url.size() + raw.size()) + million + TWICE(1);
}

}  // namespace
