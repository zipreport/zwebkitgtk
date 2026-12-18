/*
 * Copyright (C) 2026 ZWebKitGTK contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#include "config.h"
#include "CSSMarginRule.h"

#include "CSSSerializationContext.h"
#include "CSSStyleProperties.h"
#include "CSSStyleSheet.h"
#include "StyleProperties.h"
#include "StyleRule.h"
#include <wtf/text/MakeString.h>

namespace WebCore {

CSSMarginRule::CSSMarginRule(StyleRuleMargin& rule, CSSStyleSheet* parent)
    : CSSRule(parent)
    , m_marginRule(rule)
{
}

CSSMarginRule::~CSSMarginRule()
{
    if (m_propertiesCSSOMWrapper)
        m_propertiesCSSOMWrapper->clearParentRule();
}

String CSSMarginRule::name() const
{
    return m_marginRule->name();
}

CSSStyleDeclaration& CSSMarginRule::style()
{
    if (!m_propertiesCSSOMWrapper)
        m_propertiesCSSOMWrapper = StyleRuleCSSStyleProperties::create(m_marginRule->mutableProperties(), *this);
    return *m_propertiesCSSOMWrapper;
}

String CSSMarginRule::cssText() const
{
    return makeString('@', m_marginRule->name(), " { "_s,
        m_marginRule->properties().asText(CSS::defaultSerializationContext()), " }"_s);
}

void CSSMarginRule::reattach(StyleRuleBase& rule)
{
    m_marginRule = downcast<StyleRuleMargin>(rule);
    if (m_propertiesCSSOMWrapper)
        m_propertiesCSSOMWrapper->reattach(m_marginRule->mutableProperties());
}

} // namespace WebCore
