/*
 * Copyright (C) 2026 ZWebKitGTK contributors.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 */

#pragma once

#include "CSSRule.h"
#include "StyleRule.h"
#include <wtf/RefPtr.h>
#include <wtf/text/WTFString.h>

namespace WebCore {

class CSSStyleDeclaration;
class CSSStyleSheet;
class StyleRuleCSSStyleProperties;

// https://drafts.csswg.org/css-page-3/#cssmarginrule
class CSSMarginRule final : public CSSRule {
public:
    static Ref<CSSMarginRule> create(StyleRuleMargin& rule, CSSStyleSheet* sheet) { return adoptRef(*new CSSMarginRule(rule, sheet)); }

    virtual ~CSSMarginRule();

    WEBCORE_EXPORT String name() const;
    WEBCORE_EXPORT CSSStyleDeclaration& style();

private:
    CSSMarginRule(StyleRuleMargin&, CSSStyleSheet* parent);

    StyleRuleType styleRuleType() const final { return StyleRuleType::Margin; }
    String cssText() const final;
    void reattach(StyleRuleBase&) final;

    Ref<StyleRuleMargin> m_marginRule;
    RefPtr<StyleRuleCSSStyleProperties> m_propertiesCSSOMWrapper;
};

} // namespace WebCore

SPECIALIZE_TYPE_TRAITS_CSS_RULE(CSSMarginRule, StyleRuleType::Margin)
