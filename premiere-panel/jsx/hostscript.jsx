function briefcutImportBatch(delimitedPaths) {
    if (!app.project) {
        return "ERROR: No active Premiere Pro project.";
    }
    var paths = delimitedPaths.split("|||");
    var valid = [];
    for (var i = 0; i < paths.length; i++) {
        if (paths[i] && paths[i].length > 0) {
            valid.push(paths[i]);
        }
    }
    if (valid.length === 0) {
        return "ERROR: No file paths provided.";
    }

    var beforeCount = app.project.sequences.numSequences;
    var ok = app.project.importFiles(valid, true, app.project.rootItem, false);

    // Auto-open the newly imported sequence in the Premiere Pro Timeline!
    var opened = "";
    if (app.project.sequences.numSequences > beforeCount) {
        var newSeq = app.project.sequences[app.project.sequences.numSequences - 1];
        if (newSeq && newSeq.sequenceID) {
            app.project.openSequence(newSeq.sequenceID);
            opened = " | Opened sequence: " + newSeq.name;
        }
    }
    return (ok ? "OK: Imported " + valid.length + " file(s)" : "Import triggered") + opened;
}
