//! `ВЫБОР … КОНЕЦ` and its recovery.

use crate::event::NodeKind;
use crate::parser::Parser;

use super::expressions::expression;
use super::select;

const END: &[&str] = &["END", "КОНЕЦ"];
const WORDS: &[&str] = &["WHEN", "КОГДА", "THEN", "ТОГДА", "ELSE", "ИНАЧЕ", "END", "КОНЕЦ"];

pub(super) fn case_expr(p: &mut Parser) {
    let m = p.start();

    p.bump();

    let is_searched_case = p.at_keyword("WHEN") || p.at_keyword("КОГДА");

    if !is_searched_case {
        expression(p);
    }

    let mut has_when = false;
    let mut last_branch_has_value = true;
    while p.at_keyword("WHEN") || p.at_keyword("КОГДА") {
        has_when = true;
        last_branch_has_value = when_clause(p);
    }

    if !has_when && !p.missing_word_reported_here() {
        p.error_custom("в выражении CASE отсутствует 'КОГДА' / 'WHEN'");
    }

    if p.at_keyword("ELSE") || p.at_keyword("ИНАЧЕ") {
        p.bump();
        branch_value(p);
        last_branch_has_value = true;
    }

    if p.at_keyword("END") || p.at_keyword("КОНЕЦ") {
        p.bump();
    } else {
        if last_branch_has_value && !p.missing_word_reported_here() {
            p.error_missing_word("ожидалось 'КОНЕЦ' / 'END' в выражении CASE");
        }
        let mut closed = false;
        // The branches may have stopped at text out of order, with the `КОНЕЦ` further on. More
        // than one belongs here when the text has lost a `ВЫБОР`.
        while let Some(len) = tokens_before(p, END) {
            skip(p, len, None);
            p.bump();
            p.missing_word_goes_on();
            closed = true;
        }
        let field_goes_on = p.at(T![Comma]) || at_alias(p, 0);
        if !closed && !field_goes_on && !p.at_end() && !p.at_statement_separator() {
            // One stray token goes with the error. Whatever is behind it is read by the rule
            // that holds the `ВЫБОР`: it may be the alias of the field, even without a `КАК`.
            skip(p, 1, None);
        }
    }

    m.complete(p, NodeKind::SdblCaseExpr);
}

/// Returns whether a word of the `ВЫБОР` follows the branch. One that broke off before that has
/// been reported, and a missing `КОНЕЦ` would be a second error about the same text.
fn when_clause(p: &mut Parser) -> bool {
    let m = p.start();

    p.bump();
    let checkpoint = p.error_checkpoint();

    expression(p);

    let mut goes_on = true;
    if !at_then(p) {
        if !p.has_error_since(checkpoint) {
            p.error_missing_word("ожидалось 'ТОГДА' / 'THEN' после условия 'КОГДА' / 'WHEN'");
        }
        match tokens_before(p, WORDS) {
            None => goes_on = false,
            Some(0) => {}
            Some(len) => {
                // Up to any word but `ТОГДА` this is the value, if it reads as one.
                let is_value = !p.ahead(len, at_then) && p.attempt(len, expression);
                if !is_value {
                    skip(p, len, None);
                }
            }
        }
    }
    if at_then(p) {
        p.bump();
        branch_value(p);
    }

    m.complete(p, NodeKind::SdblWhenClause);
    goes_on
}

fn at_then(p: &Parser) -> bool {
    p.at_keyword("THEN") || p.at_keyword("ТОГДА")
}

/// Reads the value of a branch and skips what stands between it and the next word of the
/// `ВЫБОР`: the word would otherwise become the alias of the field, and the rest of the query
/// would leave the tree.
fn branch_value(p: &mut Parser) {
    let checkpoint = p.error_checkpoint();
    expression(p);

    if let Some(len @ 1..) = tokens_before(p, WORDS) {
        let report = !p.has_error_since(checkpoint);
        skip(p, len, report.then_some("пропуск некорректного фрагмента"));
    }
}

/// How many tokens stand before the next of `words`, all of them words of the `ВЫБОР` being read
/// and not of one inside it. `None` when the field or the clause ends first: such text says nothing
/// about where the `ВЫБОР` goes on. A bracket without a pair is a leftover like any other.
fn tokens_before(p: &mut Parser, words: &[&str]) -> Option<usize> {
    let (mut parens, mut cases) = (0u32, 0u32);
    let mut len = 0;
    loop {
        let at_any =
            |p: &Parser, words: &[&str]| words.iter().any(|word| p.nth_at_keyword(len, word));
        match p.nth(len)? {
            T![Semicolon] => return None,
            T![LParen] if p.ahead(len + 1, Parser::closing_paren_ahead) => parens += 1,
            T![RParen] if parens > 0 => parens -= 1,
            T![RParen] if p.open_group_count() > 0 => return None,
            _ if parens > 0 => {}
            T![Comma] => return None,
            // Behind a dot any word is a name.
            _ if len > 0 && p.nth(len - 1) == Some(T![Dot]) => {}
            _ if cases == 0 && at_any(p, words) => return Some(len),
            _ if at_any(p, &["CASE", "ВЫБОР"]) => cases += 1,
            _ if at_any(p, END) => cases -= 1,
            _ if at_alias(p, len) || p.ahead(len, select::is_clause_keyword) => return None,
            _ => {}
        }
        len += 1;
    }
}

/// Whether an alias with its `КАК` stands `n` tokens ahead. Without a name behind it, or before
/// `Т.Поле`, the word is as stray as any other.
fn at_alias(p: &mut Parser, n: usize) -> bool {
    p.ahead(n, super::at_the_alias_separator)
        && p.ahead(n + 1, select::at_an_alias_name)
        && p.nth(n + 2) != Some(T![Dot])
}

/// Takes the next `len` tokens as text that belongs to no rule. Without a message it is a part of
/// the fault reported before it.
fn skip(p: &mut Parser, len: usize, message: Option<&'static str>) {
    let m = p.start();
    for _ in 0..len {
        p.bump();
    }
    if let Some(message) = message {
        p.error_custom_at_marker(m, message);
    } else {
        m.complete(p, NodeKind::Error);
        p.missing_word_goes_on();
    }
}
