/*
 * Copyright (C) 2026 ZWebKitGTK contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#pragma once

#include <WebCore/StyleValueTypes.h>
#include <variant>
#include <wtf/text/AtomString.h>

namespace WebCore {
namespace Style {

// <'page'> = auto | <custom-ident>
// https://www.w3.org/TR/css-page-3/#propdef-page
struct PageName {
    PageName(CSS::Keyword::Auto)
        : m_value { CSS::Keyword::Auto { } }
    {
    }

    PageName(AtomString name)
        : m_value { WTF::move(name) }
    {
    }

    bool isAuto() const { return WTF::holdsAlternative<CSS::Keyword::Auto>(m_value); }

    const AtomString& name() const { return std::get<AtomString>(m_value); }

    template<typename... F> decltype(auto) switchOn(F&&... f) const
    {
        return WTF::switchOn(m_value, std::forward<F>(f)...);
    }

    bool operator==(const PageName&) const = default;

private:
    Variant<CSS::Keyword::Auto, AtomString> m_value;
};

// MARK: - Conversion

template<> struct CSSValueConversion<PageName> { auto operator()(BuilderState&, const CSSValue&) -> PageName; };

// MARK: - Serialization / creation

template<> struct CSSValueCreation<PageName> { auto operator()(CSSValuePool&, const ComputedStyle&, const PageName&) -> Ref<CSSValue>; };
template<> struct Serialize<PageName> { void operator()(StringBuilder&, const CSS::SerializationContext&, const ComputedStyle&, const PageName&); };

} // namespace Style
} // namespace WebCore

DEFINE_VARIANT_LIKE_CONFORMANCE(WebCore::Style::PageName)
