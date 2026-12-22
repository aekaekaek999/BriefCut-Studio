function briefcutImportBatch(jsonPaths) {
    if (!app.project) {
        return "No active Premiere Pro project.";
    }
    var paths = JSON.parse(jsonPaths);
    var ok = app.project.importFiles(paths, true, app.project.rootItem, false);
    return ok ? "Imported " + paths.length + " file(s) into Premiere Pro." : "Import failed.";
}
