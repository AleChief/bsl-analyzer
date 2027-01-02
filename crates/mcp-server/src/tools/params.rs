//! How a parameter that several tools take is read.

/// A name as the caller gave it, or `None` for a blank one: a client that fills every optional
/// field sends an empty string for what it does not ask. Taken for a name, it matches nothing and
/// the answer denies what does exist.
pub(crate) fn given_name(name: Option<&str>) -> Option<&str> {
    name.filter(|name| !name.trim().is_empty())
}
