/*
 * Copyright (C) 2026 ZWebKitGTK contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#include "config.h"
#include "StyleNamedStrings.h"

#include "CSSCustomIdentValue.h"
#include "CSSFunctionValue.h"
#include "CSSKeywordValue.h"
#include "CSSStringValue.h"
#include "CSSValueKeywords.h"
#include "CSSValueList.h"
#include "CSSValuePool.h"
#include "StyleBuilderChecking.h"
#include "StyleCustomIdent.h"
#include "StyleString.h"
#include "StyleValueTypes.h"
#include <wtf/text/MakeString.h>

namespace WebCore {
namespace Style {

auto CSSValueConversion<NamedStrings>::operator()(BuilderState& state, const CSSValue& value) -> NamedStrings
{
    if (RefPtr keywordValue = dynamicDowncast<CSSKeywordValue>(value)) {
        if (keywordValue->valueID() == CSSValueNone)
            return CSS::Keyword::None { };
        return NamedStrings(NamedStrings::Data { });
    }

    auto* groups = dynamicDowncast<CSSValueList>(value);
    if (!groups)
        return NamedStrings(NamedStrings::Data { });

    NamedStrings::Data data;
    for (auto& item : *groups) {
        auto* group = dynamicDowncast<CSSValueList>(item);
        if (!group || !group->size())
            continue;

        RefPtr customIdentValue = requiredDowncast<CSSCustomIdentValue>(state, (*group)[0]);
        if (!customIdentValue)
            continue;

        NamedString entry;
        entry.name = toStyle(customIdentValue->customIdent(), state).value;

        for (unsigned i = 1; i < group->size(); ++i) {
            auto& child = (*group)[i];
            if (RefPtr stringValue = dynamicDowncast<CSSStringValue>(child)) {
                auto string = toStyle(stringValue->string(), state).value;
                entry.literal = entry.literal.isEmpty() ? string : makeString(entry.literal, string);
            } else if (auto* function = dynamicDowncast<CSSFunctionValue>(child)) {
                if (function->name() == CSSValueContent)
                    entry.usesContent = true;
            }
        }
        data.append(WTF::move(entry));
    }
    return NamedStrings(WTF::move(data));
}

// MARK: - Serialization / creation

Ref<CSSValue> CSSValueCreation<NamedStrings>::operator()(CSSValuePool& pool, const ComputedStyle& style, const NamedStrings& value)
{
    if (value.isNone())
        return CSSKeywordValue::create(CSSValueNone);

    CSSValueListBuilder groups;
    for (auto& entry : value.values()) {
        CSSValueListBuilder group;
        group.append(createCSSValue(pool, style, CustomIdent { AtomString { entry.name } }));
        if (entry.usesContent)
            group.append(CSSFunctionValue::create(CSSValueContent));
        else if (!entry.literal.isEmpty())
            group.append(createCSSValue(pool, style, String { entry.literal }));
        groups.append(CSSValueList::createSpaceSeparated(WTF::move(group)));
    }
    return CSSValueList::createCommaSeparated(WTF::move(groups));
}

void Serialize<NamedStrings>::operator()(StringBuilder& builder, const CSS::SerializationContext&, const ComputedStyle&, const NamedStrings& value)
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
        else if (!entry.literal.isEmpty()) {
            builder.append(' ');
            builder.append(entry.literal);
        }
    }
}

} // namespace Style
} // namespace WebCore
