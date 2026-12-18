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
#include <wtf/text/WTFString.h>

namespace WebCore {
namespace Style {

// <'string-set'> = none | [ <custom-ident> <content-list> ]#
// https://drafts.csswg.org/css-gcpm/#propdef-string-set
struct NamedString {
    AtomString name;
    // For the common `content()` case we evaluate the element's content at
    // page-resolution time, so only a literal (for `<string>`) is stored here.
    WTF::String literal;
    bool usesContent { false };

    bool operator==(const NamedString&) const = default;
};

struct NamedStrings {
    using Data = Vector<NamedString>;

    NamedStrings(CSS::Keyword::None keyword)
        : m_value { keyword }
    {
    }

    NamedStrings(Data&& data)
        : m_value { WTF::move(data) }
    {
    }

    bool isNone() const { return WTF::holdsAlternative<CSS::Keyword::None>(m_value); }

    const Data& values() const { return std::get<Data>(m_value); }

    template<typename... F> decltype(auto) switchOn(F&&... f) const
    {
        return WTF::switchOn(m_value, std::forward<F>(f)...);
    }

    bool operator==(const NamedStrings&) const = default;

private:
    Variant<CSS::Keyword::None, Data> m_value;
};

// MARK: - Conversion

template<> struct CSSValueConversion<NamedStrings> { auto operator()(BuilderState&, const CSSValue&) -> NamedStrings; };

// MARK: - Serialization / creation

template<> struct CSSValueCreation<NamedStrings> { auto operator()(CSSValuePool&, const ComputedStyle&, const NamedStrings&) -> Ref<CSSValue>; };
template<> struct Serialize<NamedStrings> { void operator()(StringBuilder&, const CSS::SerializationContext&, const ComputedStyle&, const NamedStrings&); };

} // namespace Style
} // namespace WebCore

DEFINE_VARIANT_LIKE_CONFORMANCE(WebCore::Style::NamedStrings)
