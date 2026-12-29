import { createTranslator } from './i18n.js';
import { currentReleases } from '/static/gravewright_web/inside/package-library.js';

// Table controls list every installed module, language packages included;
// systems have their own section because a table uses exactly one. A
// compendium module that requires another system stays listed only while
// selected, so the GM can still deactivate it. A Django module left by an
// earlier host is not accepted and is not listed. A package has one row: the release this
// table uses or, when it uses none, the newest one.
export function tablePackages(packages, systemId, modules = []) {
  const active = pkg => modules.some(row => row.id === pkg.id && row.version === pkg.version);
  const used = new Set(packages.filter(active).map(pkg => pkg.id));
  const newest = new Set(currentReleases(packages));
  return packages.filter(pkg => !pkg.system && !pkg.django && (used.has(pkg.id) ? active(pkg) : newest.has(pkg)) && (
    !pkg.content?.requiresSystem || pkg.content.requiresSystem.id === systemId || active(pkg)
  ));
}

export function activeSystemPackage(packages, systemId, modules = []) {
  return packages.find(pkg => pkg.id === systemId && pkg.system && !pkg.django && !pkg.revoked
    && modules.some(row => row.id === pkg.id && row.version === pkg.version));
}

// The API reports only an error code, so explain activation failures here.
const ACTIVATION_ERRORS = {
  system_required: "This module requires another system, or another version of this table's system.",
  incompatible_content: "This module's compendiums use document types that this table's system does not register.",
  conflict: "Table modules changed meanwhile. Review the list and try again.",
};
const ACTIVATION_FAILED = "The table modules could not be changed. Refresh and try again.";

export function activationMessage(error) {
  return createTranslator().t(ACTIVATION_ERRORS[error?.code] ?? ACTIVATION_FAILED);
}
