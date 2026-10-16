/*
 * Copyright (C) 2026 WebPrint contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#include "config.h"
#include "StyleNamedStrings.h"

#include "CSSFunctionValue.h"
#include "CSSPrimitiveValue.h"
#include "CSSValueKeywords.h"
#include "CSSValueList.h"
#include "CSSValuePool.h"
#include "StyleBuilderChecking.h"
#include <wtf/text/MakeString.h>

namespace WebCore {
namespace Style {

auto CSSValueConversion<NamedStrings>::operator()(BuilderState&, const CSSValue& value) -> NamedStrings
{
    if (auto* primitive = dynamicDowncast<CSSPrimitiveValue>(value)) {
        if (primitive->valueID() == CSSValueNone)
            return CSS::Keyword::None { };
        return NamedStrings(NamedStrings::Data { });
    }

    NamedStrings::Data data;
    if (auto* groups = dynamicDowncast<CSSValueList>(value)) {
        for (auto& item : *groups) {
            auto* group = dynamicDowncast<CSSValueList>(item);
            if (!group || !group->size())
                continue;

            auto* nameValue = dynamicDowncast<CSSPrimitiveValue>((*group)[0]);
            if (!nameValue || !nameValue->isCustomIdent())
                continue;

            NamedString entry;
            entry.name = AtomString { nameValue->customIdent() };

            for (unsigned i = 1; i < group->size(); ++i) {
                auto& child = (*group)[i];
                if (auto* primitive = dynamicDowncast<CSSPrimitiveValue>(child)) {
                    if (primitive->isString()) {
                        auto string = primitive->stringValue();
                        entry.literal = entry.literal.isEmpty() ? string : makeString(entry.literal, string);
                    }
                } else if (auto* function = dynamicDowncast<CSSFunctionValue>(child)) {
                    if (function->name() == CSSValueContent)
                        entry.usesContent = true;
                }
            }
            data.append(WTF::move(entry));
        }
    }
    return NamedStrings(WTF::move(data));
}

// MARK: - Serialization / creation

auto CSSValueCreation<NamedStrings>::operator()(CSSValuePool&, const RenderStyle&, const NamedStrings& value) -> Ref<CSSValue>
{
    if (value.isNone())
        return CSSPrimitiveValue::create(CSSValueNone);

    CSSValueListBuilder groups;
    for (auto& entry : value.values()) {
        CSSValueListBuilder group;
        group.append(CSSPrimitiveValue::createCustomIdent(entry.name));
        if (entry.usesContent)
            group.append(CSSFunctionValue::create(CSSValueContent));
        else if (!entry.literal.isEmpty())
            group.append(CSSPrimitiveValue::create(entry.literal));
        groups.append(CSSValueList::createSpaceSeparated(WTF::move(group)));
    }
    return CSSValueList::createCommaSeparated(WTF::move(groups));
}

void Serialize<NamedStrings>::operator()(StringBuilder& builder, const CSS::SerializationContext&, const RenderStyle&, const NamedStrings& value)
{
    if (value.isNone()) {
        builder.append("none"_s);
        return;
    }
    bool first = true;
    for (auto& entry : value.values()) {
        if (!first)
            builder.append(", "_s);
        first = false;
        builder.append(entry.name);
        if (entry.usesContent)
            builder.append(" content()"_s);
        else if (!entry.literal.isEmpty())
            builder.append(' ', entry.literal);
    }
}

} // namespace Style
} // namespace WebCore
