//! Whether the disk can still hold a metadata object the resident does not know.

use std::io::ErrorKind;
use std::path::{Path, PathBuf};

use bsl_metadata::metadata_object::MdoType;
use bsl_metadata::read_object::ReadObjectKind;
use bsl_metadata::source_layout::subsystem_names;
use stdx::case::{eq_ignore_case, CaseExt};

use super::{parse_service_kind, parse_source_mdo_type, ServiceKind};
use crate::graph::input::ProjectSnapshot;

/// Whether a walk of `project` could find a declaration of this object.
///
/// Discovery names an object after its file, `<Collection>/<Name>.xml` or
/// `<Collection>/<Name>/<Name>.mdo`, whatever the `<Name>` inside says, so the names in the
/// collection directory decide the question for both layouts. Anything that leaves the
/// listing short of an answer — a kind stored elsewhere, a directory that cannot be read —
/// says `true`: only a proved absence may stand in for the walk.
///
/// `project` has to be read from the disk for this question, and to declare the roots the
/// missed answer was read over: a listing says nothing about a root that is in neither.
pub(crate) fn may_be_declared(
    project: &ProjectSnapshot,
    object_type: &str,
    object_name: &str,
    root_id: Option<&str>,
) -> bool {
    let Some(collection) = Collection::of(object_type) else { return true };
    // A root the disk does not declare holds nothing.
    let Ok(roots) = roots_looked_into(&project.configs, &collection, root_id) else {
        return false;
    };
    let chain = match collection {
        Collection::Subsystems => subsystem_names(object_name),
        _ => Some(vec![object_name]),
    };
    // Nor does a name no lookup accepts, whatever is on the disk.
    let Some(chain) = chain else { return false };
    listed_along(roots, &collection, &chain).map_or(true, |found| {
        found.iter().any(|path| !project.user_excluded.is_excluded_resolved(path))
    })
}

/// The roots a lookup of this type reads its answer from.
fn roots_looked_into(
    configs: &ide::WorkspaceConfigsSnapshot,
    collection: &Collection,
    root_id: Option<&str>,
) -> Result<Vec<PathBuf>, String> {
    let from_one_root = matches!(collection, Collection::Roles);
    if root_id.is_none() && !from_one_root {
        return Ok(configs.designer_order().map(|index| configs.paths[index].1.clone()).collect());
    }
    let visible = configs.inspection_roots(root_id)?.into_iter().map(|(_, path)| path);
    // The selected root comes last. A namesake in a root behind it is no evidence of a role.
    Ok(if from_one_root { visible.rev().take(1).collect() } else { visible.collect() })
}

/// The entries that spell the last name of `chain`, reached from `roots` through one
/// collection directory per name.
fn listed_along(
    roots: Vec<PathBuf>,
    collection: &Collection,
    chain: &[&str],
) -> std::io::Result<Vec<PathBuf>> {
    let mut owners = roots;
    for name in chain {
        let mut found = Vec::new();
        for owner in &owners {
            for directory in children_where(owner, |child| collection.is_stored_in(child))? {
                found.extend(children_where(&directory, |child| spells(child, name))?);
            }
        }
        owners = found;
    }
    Ok(owners)
}

/// The children of `dir` whose name is `wanted`; a `dir` that is absent or a file has none.
///
/// Listed rather than probed by path: an object name ignores letter case, and a path does
/// not on every file system.
fn children_where(dir: &Path, wanted: impl Fn(&str) -> bool) -> std::io::Result<Vec<PathBuf>> {
    let entries = match std::fs::read_dir(dir) {
        Ok(entries) => entries,
        Err(error) if matches!(error.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory) => {
            return Ok(Vec::new())
        }
        Err(error) => return Err(error),
    };
    let mut found = Vec::new();
    for entry in entries {
        let entry = entry?;
        if entry.file_name().to_str().is_some_and(&wanted) {
            found.push(entry.path());
        }
    }
    Ok(found)
}

/// Whether a directory entry is the descriptor or the directory of the object `name`.
///
/// The name indexes fold by [`CaseExt::fold_lower`], the role lookup compares by
/// [`eq_ignore_case`], and neither relation contains the other. A name is absent only when
/// both say so. The remaining lookups go by path and fold ASCII alone, which is narrower
/// than either: a name in another letter case may cost them a walk, never an answer.
fn spells(entry: &str, name: &str) -> bool {
    let same = |found: &str| eq_ignore_case(found, name) || found.fold_lower() == name.fold_lower();
    let stem = Path::new(entry).file_stem().and_then(|stem| stem.to_str());
    same(entry) || stem.is_some_and(same)
}

/// The directory of a configuration root that declares the objects of one type.
enum Collection {
    Mdo(MdoType),
    Named(&'static str),
    Roles,
    /// Holds itself: a nested subsystem is kept in the collection of its parent.
    Subsystems,
}

impl Collection {
    /// Mirrors the dispatch order of [`super::object_from_db`]. `None` for a type whose
    /// objects are not entries of a collection: an external object is a root of its own.
    fn of(object_type: &str) -> Option<Self> {
        if super::source_cards::is_scheduled_job(object_type) {
            return Some(Self::Named("ScheduledJobs"));
        }
        if let Some(kind) = ReadObjectKind::parse(object_type) {
            return Some(Self::Named(kind.collection()));
        }
        if let Some(kind) = parse_service_kind(object_type) {
            return Some(Self::Named(match kind {
                ServiceKind::Http => "HTTPServices",
                ServiceKind::Web => "WebServices",
                ServiceKind::Integration => "IntegrationServices",
            }));
        }
        match parse_source_mdo_type(object_type).ok()? {
            MdoType::Role => Some(Self::Roles),
            MdoType::Subsystem => Some(Self::Subsystems),
            MdoType::EventSubscription => Some(Self::Named("EventSubscriptions")),
            MdoType::ExternalDataProcessor | MdoType::ExternalReport => None,
            kind @ (MdoType::Catalog
            | MdoType::Document
            | MdoType::InformationRegister
            | MdoType::AccumulationRegister
            | MdoType::AccountingRegister
            | MdoType::CalculationRegister
            | MdoType::ChartOfCharacteristicTypes
            | MdoType::ChartOfAccounts
            | MdoType::ChartOfCalculationTypes
            | MdoType::BusinessProcess
            | MdoType::Task
            | MdoType::Enum
            | MdoType::ExchangePlan
            | MdoType::ExternalDataSource
            | MdoType::Constant
            | MdoType::DataProcessor
            | MdoType::Report
            | MdoType::Queue
            | MdoType::PaletteColor
            | MdoType::CommonModule) => Some(Self::Mdo(kind)),
        }
    }

    fn is_stored_in(&self, directory: &str) -> bool {
        match self {
            Self::Mdo(kind) => {
                bsl_metadata::module_path::collection_directory(directory) == Some(*kind)
            }
            Self::Named(name) => eq_ignore_case(name, directory),
            Self::Subsystems => eq_ignore_case("Subsystems", directory),
            Self::Roles => bsl_metadata::source_layout::inspection_container_aliases("Roles")
                .iter()
                .any(|alias| eq_ignore_case(alias, directory)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn write(root: &Path, rel: &str) {
        let path = root.join(rel);
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::write(path, "").unwrap();
    }

    /// A configuration under `src/cf` with an extension beside it, as the disk declares them.
    fn workspace() -> tempfile::TempDir {
        let dir = stdx::test_temp::tempdir().unwrap();
        for (root, name) in [("src/cf", "Конфа"), ("src/cfe/Расш", "Расш")] {
            std::fs::create_dir_all(dir.path().join(root)).unwrap();
            std::fs::write(
                dir.path().join(root).join("Configuration.xml"),
                format!("<Configuration><Name>{name}</Name></Configuration>"),
            )
            .unwrap();
        }
        dir
    }

    fn declared(dir: &Path, object_type: &str, name: &str, root_id: Option<&str>) -> bool {
        let project = ProjectSnapshot::load(dir);
        assert!(project.validated, "the fixture is a valid project");
        may_be_declared(&project, object_type, name, root_id)
    }

    /// Every type the tool resolves is looked for in the directory its descriptors are kept
    /// in. A type sent to the wrong directory would call a present object absent, and the
    /// caller would be told so without a walk.
    #[test]
    fn every_type_is_looked_for_in_its_own_collection() {
        for (object_type, collection) in [
            ("Catalog", "Catalogs"),
            ("Document", "Documents"),
            ("InformationRegister", "InformationRegisters"),
            ("AccumulationRegister", "AccumulationRegisters"),
            ("AccountingRegister", "AccountingRegisters"),
            ("CalculationRegister", "CalculationRegisters"),
            ("ChartOfCharacteristicTypes", "ChartsOfCharacteristicTypes"),
            ("ChartOfAccounts", "ChartsOfAccounts"),
            ("ChartOfCalculationTypes", "ChartsOfCalculationTypes"),
            ("BusinessProcess", "BusinessProcesses"),
            ("Task", "Tasks"),
            ("Enum", "Enums"),
            ("ExchangePlan", "ExchangePlans"),
            ("ExternalDataSource", "ExternalDataSources"),
            ("Constant", "Constants"),
            ("DataProcessor", "DataProcessors"),
            ("Report", "Reports"),
            ("Queue", "Queues"),
            ("PaletteColor", "PaletteColors"),
            ("CommonModule", "CommonModules"),
            ("EventSubscription", "EventSubscriptions"),
            ("Subsystem", "Subsystems"),
            ("Role", "Roles"),
            ("ScheduledJob", "ScheduledJobs"),
            ("FunctionalOption", "FunctionalOptions"),
            ("CommonCommand", "CommonCommands"),
            ("CommonPicture", "CommonPictures"),
            ("HTTPService", "HTTPServices"),
            ("WebService", "WebServices"),
            ("IntegrationService", "IntegrationServices"),
        ] {
            let dir = workspace();
            std::fs::create_dir_all(dir.path().join("src/cf").join(collection)).unwrap();
            assert!(!declared(dir.path(), object_type, "Искомый", None), "{object_type}: absent");
            write(dir.path(), &format!("src/cf/{collection}/Искомый.xml"));
            assert!(declared(dir.path(), object_type, "Искомый", None), "{object_type}: present");
        }
    }

    /// An object name ignores letter case and a path does not, so a probe by path would
    /// answer "absent" for an object the walk finds.
    #[test]
    fn a_name_is_found_whatever_its_letter_case_and_layout() {
        for file in ["Catalogs/Товары.xml", "Catalogs/Товары/Товары.mdo", "catalogs/ТОВАРЫ.XML"]
        {
            let dir = workspace();
            write(dir.path(), &format!("src/cf/{file}"));
            assert!(declared(dir.path(), "Справочник", "товары", None), "{file}");
            assert!(!declared(dir.path(), "Справочник", "Товар", None), "{file}: a prefix");
            assert!(!declared(dir.path(), "Документ", "Товары", None), "{file}: another type");
        }
    }

    #[test]
    fn an_object_of_an_extension_alone_is_found() {
        let dir = workspace();
        write(dir.path(), "src/cfe/Расш/Catalogs/Товары.xml");
        assert!(declared(dir.path(), "Catalog", "Товары", None));
    }

    /// A role answers for one root, so a namesake elsewhere is no reason to walk.
    #[test]
    fn a_role_is_looked_for_in_the_selected_root_alone() {
        let dir = workspace();
        write(dir.path(), "src/cf/Roles/Базовая.xml");
        write(dir.path(), "src/cfe/Расш/Роли/Своя.xml");
        assert!(declared(dir.path(), "Role", "базовая", None));
        assert!(!declared(dir.path(), "Role", "Базовая", Some("Расш")));
        assert!(declared(dir.path(), "Role", "Своя", Some("Расш")));
        assert!(!declared(dir.path(), "Role", "Своя", None));
        assert!(!declared(dir.path(), "Role", "Своя", Some("НетТакогоКорня")));
    }

    #[test]
    fn a_nested_subsystem_is_found_through_its_parents() {
        let dir = workspace();
        write(dir.path(), "src/cf/Subsystems/Продажи.xml");
        write(dir.path(), "src/cf/Subsystems/Продажи/Subsystems/Розница.xml");
        assert!(declared(dir.path(), "Subsystem", "Продажи.Subsystem.Розница", None));
        assert!(!declared(dir.path(), "Subsystem", "Продажи.Subsystem.Опт", None));
        assert!(!declared(dir.path(), "Subsystem", "Закупки.Subsystem.Розница", None));
        assert!(!declared(dir.path(), "Subsystem", "Розница", None));
    }

    /// The spellings `subsystem_names` refuses resolve nowhere, whatever is on the disk.
    #[test]
    fn a_subsystem_chain_no_lookup_accepts_is_absent() {
        let dir = workspace();
        write(dir.path(), "src/cf/Subsystems/Продажи.xml");
        for name in ["Продажи.Розница", "Продажи.Subsystem", "Продажи.Catalog.Розница", "."]
        {
            assert!(!declared(dir.path(), "Subsystem", name, None), "{name}");
        }
    }

    /// A requested name is compared with what a directory lists and never joined to a path.
    #[test]
    fn a_name_cannot_lead_out_of_its_collection() {
        let dir = workspace();
        write(dir.path(), "src/cf/Documents/Заказ.xml");
        write(dir.path(), "src/cf/Catalogs/Товары/Forms/Форма.xml");
        write(dir.path(), "src/cf/Subsystems/Продажи.xml");
        let outside = dir.path().join("src/cf/Documents/Заказ");
        for name in [
            "../Documents/Заказ",
            "..\\Documents\\Заказ",
            "Товары/Forms/Форма",
            "./Товары",
            "..",
            ".",
            "/",
            "",
            outside.to_str().unwrap(),
        ] {
            for object_type in ["Catalog", "Subsystem", "Role", "CommonCommand"] {
                assert!(!declared(dir.path(), object_type, name, None), "{object_type} {name:?}");
            }
        }
        assert!(declared(dir.path(), "Document", "Заказ", None), "control: it is there");
    }

    /// The two foldings lookups use disagree on a final sigma, and only an answer that
    /// satisfies both is an absence.
    #[test]
    fn a_name_equal_under_either_folding_is_found() {
        let dir = workspace();
        write(dir.path(), "src/cf/Catalogs/ΟΔΟΣ.xml");
        for name in ["οδος", "οδοσ"] {
            assert!(declared(dir.path(), "Catalog", name, None), "{name}");
        }
        assert_ne!("ΟΔΟΣ".fold_lower(), "οδοσ".fold_lower(), "control: one folding differs");
        assert!(!eq_ignore_case("ΟΔΟΣ", "οδος"), "control: and the other one there");
    }

    /// A chart of accounts asked for in one root is composed over what that root sees.
    #[test]
    fn a_selected_root_leaves_out_the_roots_it_does_not_see() {
        let dir = workspace();
        write(dir.path(), "src/cf/ChartsOfAccounts/Общий.xml");
        write(dir.path(), "src/cfe/Расш/ChartsOfAccounts/Свой.xml");
        assert!(declared(dir.path(), "ChartOfAccounts", "Свой", Some("Расш")));
        assert!(declared(dir.path(), "ChartOfAccounts", "Общий", Some("Расш")));
        assert!(declared(dir.path(), "ChartOfAccounts", "Общий", Some("")));
        assert!(!declared(dir.path(), "ChartOfAccounts", "Свой", Some("")));
        assert!(!declared(dir.path(), "ChartOfAccounts", "Общий", Some("НетТакогоКорня")));
    }

    #[test]
    fn an_excluded_declaration_is_absent() {
        let dir = workspace();
        write(dir.path(), "src/cf/Catalogs/Товары.xml");
        assert!(declared(dir.path(), "Catalog", "Товары", None), "control: not excluded yet");
        std::fs::write(
            dir.path().join("bsl-analyzer.toml"),
            "[source]\nroot = \"src/cf\"\nexclude = [\"src/cf/Catalogs\"]\n",
        )
        .unwrap();
        assert!(!declared(dir.path(), "Catalog", "Товары", None));
    }

    /// A folder of sources with no `Configuration.xml` is its own root, as it is for lookups.
    #[test]
    fn a_folder_without_a_configuration_is_looked_into() {
        let dir = stdx::test_temp::tempdir().unwrap();
        write(dir.path(), "Catalogs/Товары.xml");
        assert!(declared(dir.path(), "Catalog", "Товары", None));
        assert!(!declared(dir.path(), "Catalog", "Призрак", None));
    }

    #[test]
    fn a_type_kept_outside_the_collections_is_not_called_absent() {
        let dir = workspace();
        assert!(declared(dir.path(), "ExternalReport", "Отчет", None));
        assert!(declared(dir.path(), "ExternalDataProcessor", "Обработка", None));
    }

    /// A link that leads to itself is there and cannot be listed. Unlike a directory without
    /// permissions, it stops a privileged user as well.
    #[cfg(unix)]
    #[test]
    fn a_collection_that_cannot_be_listed_is_not_called_empty() {
        let dir = workspace();
        let collection = dir.path().join("src/cf/Catalogs");
        std::os::unix::fs::symlink(&collection, &collection).unwrap();
        assert!(declared(dir.path(), "Catalog", "Товары", None));
        assert!(!declared(dir.path(), "Document", "Товары", None), "control: another type");
    }
}
