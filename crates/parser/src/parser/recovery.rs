//! Small lookahead and error-position helpers used by SDBL recovery.

use super::{Event, Parser};

impl<'a> Parser<'a> {
    /// Whether an error was reported since `checkpoint` at the current position
    /// (with no significant token consumed after it).
    pub(crate) fn has_error_here_since(&self, checkpoint: usize) -> bool {
        self.events[checkpoint..]
            .iter()
            .rev()
            .find_map(|event| match event {
                Event::Token { .. } => Some(false),
                Event::Error(_) | Event::ErrorWithSpan { .. } => Some(true),
                _ => None,
            })
            .unwrap_or(false)
    }

    pub(crate) fn pos(&self) -> usize {
        self.pos
    }

    pub(crate) fn end(&self) -> usize {
        self.end
    }

    pub(crate) fn case_depth(&self) -> u32 {
        self.case_depth
    }

    pub(crate) fn in_case(&mut self, rule: impl FnOnce(&mut Self)) {
        self.case_depth += 1;
        rule(self);
        self.case_depth -= 1;
    }

    /// Returns the matching closer position for `abs_pos` from a lazily-built jump table.
    pub(crate) fn sdbl_case_jump(
        &mut self,
        abs_pos: usize,
        build: impl FnOnce(&mut Self) -> Vec<u32>,
    ) -> Option<usize> {
        if self.sdbl_case_jumps.get().is_none() {
            let saved_pos = self.pos;
            let saved_end = self.end;
            self.pos = 0;
            self.end = self.input.len();
            let jumps = build(self);
            self.pos = saved_pos;
            self.end = saved_end;
            let _ = self.sdbl_case_jumps.set(jumps);
        }
        self.sdbl_case_jumps
            .get()
            .and_then(|jumps| jumps.get(abs_pos).copied())
            .filter(|&target| target != u32::MAX)
            .map(|target| target as usize)
    }
}
