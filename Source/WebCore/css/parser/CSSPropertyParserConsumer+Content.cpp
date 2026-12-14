/*
 * Copyright (C) 2016-2023 Apple Inc. All rights reserved.
 * Copyright (C) 2024 Samuel Weinig <sam@webkit.org>
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions
 * are met:
 * 1. Redistributions of source code must retain the above copyright
 *    notice, this list of conditions and the following disclaimer.
 * 2. Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in the
 *    documentation and/or other materials provided with the distribution.
 *
 * THIS SOFTWARE IS PROVIDED BY APPLE INC. ``AS IS'' AND ANY
 * EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
 * PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL APPLE INC. OR
 * CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
 * EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
 * PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY
 * OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
 * (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */

#include "config.h"
#include "CSSPropertyParserConsumer+Content.h"
#include "CSSCustomIdentValue.h"
#include "CSSString.h"
#include "CSSStringValue.h"

#include "CSSContentValue.h"
#include "CSSParserContext.h"
#include "CSSParserTokenRange.h"
#include "CSSFunctionValue.h"
#include "CSSParserTokenRangeGuard.h"
#include "CSSPrimitiveValue.h"
#include "CSSPropertyParserConsumer+CounterStyles.h"
#include "CSSPropertyParserConsumer+Ident.h"
#include "CSSPropertyParserConsumer+Image.h"
#include "CSSPropertyParserConsumer+Lists.h"
#include "CSSPropertyParserConsumer+Primitives.h"
#include "CSSPropertyParserConsumer+String.h"
#include "CSSPropertyParserState.h"
#include "CSSPropertyParsing.h"
#include "CSSQuotesValue.h"
#include "CSSValueKeywords.h"
#include <wtf/text/MakeString.h>
#include "CSSValueList.h"
#include "CSSValuePair.h"

namespace WebCore {
namespace CSSPropertyParserHelpers {

static std::optional<CSS::Quotes> consumeUnresolvedQuotes(CSSParserTokenRange& range, CSS::PropertyParserState&)
{
    // <'quotes'> = auto | none | match-parent | [ <string> <string> ]+
    // https://drafts.csswg.org/css-content-3/#propdef-quotes

    // FIXME: Support `match-parent`.

    CSSParserTokenRangeGuard guard { range };

    switch (range.peek().id()) {
    case CSSValueNone:
        range.consumeIncludingWhitespace();
        guard.commit();
        return CSS::Quotes { CSS::Keyword::None { } };
    case CSSValueAuto:
        range.consumeIncludingWhitespace();
        guard.commit();
        return CSS::Quotes { CSS::Keyword::Auto { } };
    default:
        break;
    }

    CSS::Quotes::Data openClosePairs;
    while (!range.atEnd()) {
        auto openQuote = consumeUnresolvedString(range);
        if (!openQuote)
            return std::nullopt;
        auto closeQuote = consumeUnresolvedString(range);
        if (!closeQuote)
            return std::nullopt;

        openClosePairs.value.append(WTF::move(*openQuote));
        openClosePairs.value.append(WTF::move(*closeQuote));
    }
    if (openClosePairs.isEmpty())
        return std::nullopt;

    guard.commit();
    return CSS::Quotes { WTF::move(openClosePairs) };
}

RefPtr<CSSValue> consumeQuotes(CSSParserTokenRange& range, CSS::PropertyParserState& state)
{
    // <'quotes'> = auto | none | match-parent | [ <string> <string> ]+
    // https://drafts.csswg.org/css-content-3/#propdef-quotes

    // FIXME: Support `match-parent`.

    if (auto unresolved = consumeUnresolvedQuotes(range, state))
        return CSSQuotesValue::create(WTF::move(*unresolved));
    return nullptr;
}

static std::optional<CSS::Content::CounterFunction> consumeUnresolvedContentCounterFunction(CSSParserTokenRange args, CSS::PropertyParserState& state)
{
    // counter()  =  counter( <counter-name>, <counter-style>?@(default=decimal) )
    // https://www.w3.org/TR/css-lists-3/#funcdef-counter

    auto customIdent = consumeUnresolvedCustomIdent(args, state);
    if (!customIdent)
        return std::nullopt;

    std::optional<CSS::CounterStyle> counterStyle;
    if (consumeCommaIncludingWhitespace(args)) {
        counterStyle = consumeUnresolvedCounterStyle(args, state);
        if (!counterStyle)
            return std::nullopt;
    } else
        counterStyle = CSS::CounterStyle { CSS::Keyword { CSSValueDecimal } };

    if (!args.atEnd())
        return std::nullopt;

    return CSS::Content::CounterFunction {
        .parameters {
            WTF::move(*customIdent),
            WTF::move(*counterStyle)
        }
    };
}

static std::optional<CSS::Content::CountersFunction> consumeUnresolvedContentCountersFunction(CSSParserTokenRange args, CSS::PropertyParserState& state)
{
    // counters() = counters( <counter-name>, <string>, <counter-style>?@(default=decimal) )
    // https://www.w3.org/TR/css-lists-3/#funcdef-counters

    auto customIdent = consumeUnresolvedCustomIdent(args, state);
    if (!customIdent)
        return std::nullopt;

    if (!consumeCommaIncludingWhitespace(args))
        return std::nullopt;

    auto separator = consumeUnresolvedString(args);
    if (!separator)
        return std::nullopt;

    std::optional<CSS::CounterStyle> counterStyle;
    if (consumeCommaIncludingWhitespace(args)) {
        counterStyle = consumeUnresolvedCounterStyle(args, state);
        if (!counterStyle)
            return std::nullopt;
    } else
        counterStyle = CSS::CounterStyle { CSS::Keyword { CSSValueDecimal } };

    if (!args.atEnd())
        return std::nullopt;

    return CSS::Content::CountersFunction {
        .parameters {
            WTF::move(*customIdent),
            WTF::move(*separator),
            WTF::move(*counterStyle)
        }
    };
}

static std::optional<CSS::Content::LegacyAttrFunction> consumeUnresolvedContentLegacyAttrFunction(CSSParserTokenRange args, CSS::PropertyParserState& state)
{
    // FIXME: Remove this when removing the `cssAttrSubstitutionFunctionEnabled` setting.

    if (args.peek().type() != IdentToken)
        return std::nullopt;

    auto token = args.consumeIncludingWhitespace();

    auto attrName = [&] {
        if (state.context.isHTMLDocument)
            return CSS::CustomIdent { token.value().convertToASCIILowercaseAtom() };
        return CSS::CustomIdent { token.value().toAtomString() };
    }();

    if (!args.atEnd() && !consumeCommaIncludingWhitespace(args))
        return std::nullopt;

    std::optional<CSS::String> fallback;
    if (args.peek().type() == StringToken) {
        token = args.consumeIncludingWhitespace();
        fallback = CSS::String { token.value().toString() };
    }

    if (!args.atEnd())
        return std::nullopt;

    return CSS::Content::LegacyAttrFunction {
        .parameters = {
            WTF::move(attrName),
            WTF::move(fallback),
        }
    };
}

RefPtr<CSSValue> consumeStringSet(CSSParserTokenRange& range, CSS::PropertyParserState& state)
{
    if (range.peek().id() == CSSValueNone)
        return consumeIdent(range);

    CSSValueListBuilder groups;
    while (!range.atEnd()) {
        auto name = consumeCustomIdent(range, state);
        if (!name)
            return nullptr;
        CSSValueListBuilder group;
        group.append(name.releaseNonNull());
        bool sawItem = false;
        while (!range.atEnd() && range.peek().type() != CommaToken) {
            if (auto string = consumeString(range)) {
                group.append(string.releaseNonNull());
                sawItem = true;
                continue;
            }
            if (range.peek().type() == FunctionToken && range.peek().functionId() == CSSValueContent) {
                consumeFunction(range);
                group.append(CSSFunctionValue::create(CSSValueContent));
                sawItem = true;
                continue;
            }
            break;
        }
        if (!sawItem)
            return nullptr;
        groups.append(CSSValueList::createSpaceSeparated(WTF::move(group)));
        if (!consumeCommaIncludingWhitespace(range))
            break;
    }
    return CSSValueList::createCommaSeparated(WTF::move(groups));
}

RefPtr<CSSValue> consumePageName(CSSParserTokenRange& range, CSS::PropertyParserState&)
{
    // <'page'> = auto | <custom-ident>; store the name (auto becomes the keyword).
    if (range.peek().id() == CSSValueAuto) {
        consumeIdent(range);
        return CSSKeywordValue::create(CSSValueAuto);
    }
    if (range.peek().type() != IdentToken)
        return nullptr;
    return CSSCustomIdentValue::create(CSS::CustomIdent { range.consumeIncludingWhitespace().value().toAtomString() });
}

static std::optional<CSS::Content> consumeUnresolvedContent(CSSParserTokenRange& range, CSS::PropertyParserState& state)
{
    // Standard says this should be:
    //
    // <'content'> = normal | none | [ <content-replacement> | <content-list> ] [/ [ <string> | <counter> | <attr()> ]+ ]?
    // https://drafts.csswg.org/css-content-3/#propdef-content

    CSSParserTokenRangeGuard guard { range };

    switch (range.peek().id()) {
    case CSSValueNone:
        range.consumeIncludingWhitespace();
        guard.commit();
        return CSS::Content { CSS::Keyword::None { } };
    case CSSValueNormal:
        range.consumeIncludingWhitespace();
        guard.commit();
        return CSS::Content { CSS::Keyword::Normal { } };
    default:
        break;
    }

    auto consumeVisibleContentListItem = [&] -> std::optional<CSS::Content::VisibleContentListItem> {
        if (range.peek().type() == FunctionToken && equalLettersIgnoringASCIICase(range.peek().value(), "element"_s)
            && (state.currentRule == StyleRuleType::Page || state.currentRule == StyleRuleType::Margin)) {
            // content: element(NAME) — running element content, resolved like string(NAME).
            auto args = consumeFunction(range);
            auto token = args.consumeIncludingWhitespace();
            if (token.type() != IdentToken || !args.atEnd())
                return std::nullopt;
            CSS::Content::NamedString named;
            named.name = CSS::CustomIdent { AtomString { token.value().toString() } };
            named.isElement = true;
            return named;
        }

        if (auto string = consumeUnresolvedString(range))
            return CSS::Content::Text { WTF::move(*string) };

        if (auto image = consumeImage(range, state))
            return CSS::Content::Image { CSS::ImageWrapper { image.releaseNonNull() } };

        if (auto quote = consumeSpecificUnresolvedIdent<CSS::Content::Quote::Value>(range))
            return CSS::Content::Quote { WTF::move(*quote) };

        switch (range.peek().functionId()) {
        case CSSValueAttr:
            return consumeUnresolvedContentLegacyAttrFunction(consumeFunction(range), state);
        case CSSValueCounter:
            return consumeUnresolvedContentCounterFunction(consumeFunction(range), state);
        case CSSValueCounters:
            return consumeUnresolvedContentCountersFunction(consumeFunction(range), state);
        case CSSValueTargetCounter: {
            // target-counter( attr( <ident> ) , <custom-ident> )
            auto args = consumeFunction(range);
            if (args.peek().functionId() != CSSValueAttr)
                return std::nullopt;
            auto attrArgs = consumeFunction(args);
            auto attrToken = attrArgs.consumeIncludingWhitespace();
            if (attrToken.type() != IdentToken || !attrArgs.atEnd())
                return std::nullopt;
            if (!consumeCommaIncludingWhitespace(args))
                return std::nullopt;
            auto counterToken = args.consumeIncludingWhitespace();
            if (counterToken.type() != IdentToken || !args.atEnd())
                return std::nullopt;
            return CSS::Content::TargetCounter {
                .parameters = {
                    CSS::CustomIdent { AtomString { attrToken.value().toString() } },
                    CSS::CustomIdent { AtomString { counterToken.value().toString() } },
                }
            };
        }
        case CSSValueString: {
            // `string()` is only valid in a page margin box (CSS GCPM).
            if (state.currentRule != StyleRuleType::Page && state.currentRule != StyleRuleType::Margin)
                return std::nullopt;
            // string( <custom-ident> [ , first | start | last ]? )
            auto args = consumeFunction(range);
            auto token = args.consumeIncludingWhitespace();
            if (token.type() != IdentToken)
                return std::nullopt;
            String name = token.value().toString();
            String mode;
            if (consumeCommaIncludingWhitespace(args)) {
                auto modeToken = args.consumeIncludingWhitespace();
                if (modeToken.type() != IdentToken || !args.atEnd())
                    return std::nullopt;
                mode = modeToken.value().toString().convertToASCIILowercase();
                if (mode != "first"_s && mode != "start"_s && mode != "last"_s)
                    return std::nullopt;
            } else if (!args.atEnd())
                return std::nullopt;
            CSS::Content::NamedString named;
            named.name = CSS::CustomIdent { AtomString { name } };
            if (!mode.isEmpty())
                named.mode = CSS::CustomIdent { AtomString { mode } };
            return named;
        }
        default:
            break;
        }

        return std::nullopt;
    };

    auto consumeVisibleContentList = [&] -> std::optional<CSS::Content::VisibleContentList> {
        CSS::Content::VisibleContentList result;

        bool shouldEnd = false;
        do {
            auto item = consumeVisibleContentListItem();
            if (!item)
                return std::nullopt;

            result.value.append(WTF::move(*item));

            // Visible content parsing ends at '/' or end of range.
            if (!range.atEnd()) {
                auto value = range.peek();
                if (value.type() == DelimiterToken && value.delimiter() == '/')
                    shouldEnd = true;
            }
            shouldEnd = shouldEnd || range.atEnd();
        } while (!shouldEnd);

        return result;
    };

    auto consumeAltContentListItem = [&] -> std::optional<CSS::Content::AltContentListItem> {
        if (auto string = consumeUnresolvedString(range))
            return CSS::Content::Text { WTF::move(*string) };

        // FIXME: <alt-content> should support <counter> as well.
        switch (range.peek().functionId()) {
        case CSSValueAttr:
            return consumeUnresolvedContentLegacyAttrFunction(consumeFunction(range), state);
        default:
            break;
        }

        return std::nullopt;
    };

    auto consumeAltContentList = [&] -> std::optional<CSS::Content::AltContentList> {
        CSS::Content::AltContentList result;

        do {
            auto item = consumeAltContentListItem();
            if (!item)
                return std::nullopt;

            result.value.append(WTF::move(*item));
        } while (!range.atEnd());

        return result;
    };

    auto visibleContent = consumeVisibleContentList();
    if (!visibleContent)
        return std::nullopt;

    if (consumeSlashIncludingWhitespace(range)) {
        auto altContent = consumeAltContentList();
        if (!altContent)
            return std::nullopt;

        guard.commit();
        return CSS::Content::Data {
            WTF::move(*visibleContent),
            WTF::move(altContent)
        };
    }

    guard.commit();
    return CSS::Content::Data {
        WTF::move(*visibleContent),
        std::nullopt
    };
}

RefPtr<CSSValue> consumeContent(CSSParserTokenRange& range, CSS::PropertyParserState& state)
{
    if (auto unresolved = consumeUnresolvedContent(range, state))
        return CSSContentValue::create(WTF::move(*unresolved));
    return nullptr;
}

} // namespace CSSPropertyParserHelpers
} // namespace WebCore
