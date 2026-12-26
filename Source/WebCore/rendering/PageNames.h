// ZWebKit: css-page-3 "using named pages", shared by layout and the page context.
#pragma once

#include <wtf/text/AtomString.h>

namespace WebCore {

class RenderBox;
class RenderElement;

// `page` is not inherited, but `auto` uses the parent's value.
AtomString usedPageName(const RenderElement&);

// Whether pages can break between the children of the box, so that these name the pages.
bool childrenNamePages(const RenderBox&);

// Floats, positioned boxes, legends and empty boxes do not name a page.
bool canNamePage(const RenderBox&);

} // namespace WebCore
