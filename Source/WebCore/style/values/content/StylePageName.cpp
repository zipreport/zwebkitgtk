/*
 * Copyright (C) 2026 WebPrint contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#include "config.h"
#include "StylePageName.h"

#include "CSSPrimitiveValue.h"
#include "CSSValueKeywords.h"
#include "CSSValuePool.h"
#include "StyleBuilderChecking.h"

namespace WebCore {
namespace Style {

auto CSSValueConversion<PageName>::operator()(BuilderState&, const CSSValue& value) -> PageName
{
    if (auto* primitive = dynamicDowncast<CSSPrimitiveValue>(value)) {
        if (primitive->valueID() == CSSValueAuto)
            return CSS::Keyword::Auto { };
        if (primitive->isCustomIdent())
            return PageName(AtomString { primitive->customIdent() });
        if (primitive->isString())
            return PageName(AtomString { primitive->stringValue() });
    }
    return PageName(AtomString { });
}

auto CSSValueCreation<PageName>::operator()(CSSValuePool&, const RenderStyle&, const PageName& value) -> Ref<CSSValue>
{
    if (value.isAuto())
        return CSSPrimitiveValue::create(CSSValueAuto);
    return CSSPrimitiveValue::createCustomIdent(value.name());
}

void Serialize<PageName>::operator()(StringBuilder& builder, const CSS::SerializationContext&, const RenderStyle&, const PageName& value)
{
    if (value.isAuto()) {
        builder.append("auto"_s);
        return;
    }
    builder.append(value.name());
}

} // namespace Style
} // namespace WebCore
