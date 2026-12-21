/*
 * Copyright (C) 2026 ZWebKitGTK contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#include "config.h"
#include "StylePageName.h"

#include "CSSCustomIdentValue.h"
#include "CSSKeywordValue.h"
#include "CSSStringValue.h"
#include "CSSValueKeywords.h"
#include "CSSValuePool.h"
#include "StyleBuilderChecking.h"
#include "StyleCustomIdent.h"
#include "StyleString.h"
#include "StyleValueTypes.h"

namespace WebCore {
namespace Style {

auto CSSValueConversion<PageName>::operator()(BuilderState& state, const CSSValue& value) -> PageName
{
    if (RefPtr keywordValue = dynamicDowncast<CSSKeywordValue>(value)) {
        if (keywordValue->valueID() == CSSValueAuto)
            return CSS::Keyword::Auto { };
        return PageName(AtomString { });
    }
    if (RefPtr stringValue = dynamicDowncast<CSSStringValue>(value))
        return PageName(AtomString { toStyle(stringValue->string(), state).value });
    if (RefPtr customIdentValue = dynamicDowncast<CSSCustomIdentValue>(value))
        return PageName(AtomString { toStyle(customIdentValue->customIdent(), state).value });
    return PageName(AtomString { });
}

Ref<CSSValue> CSSValueCreation<PageName>::operator()(CSSValuePool& pool, const ComputedStyle& style, const PageName& value)
{
    if (value.isAuto())
        return CSSKeywordValue::create(CSSValueAuto);
    return CSSCustomIdentValue::create(CSS::CustomIdent { AtomString { value.name() } });
}

void Serialize<PageName>::operator()(StringBuilder& builder, const CSS::SerializationContext&, const ComputedStyle&, const PageName& value)
{
    if (value.isAuto()) {
        builder.append("auto"_s);
        return;
    }
    builder.append(value.name());
}

} // namespace Style
} // namespace WebCore
