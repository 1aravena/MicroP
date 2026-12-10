/* Web app de Apps Script. Configurar DRIVE_KEY y FOLDER_ID en propiedades del script. */
function doPost(e) {
  let lock;
  try {
    const props = PropertiesService.getScriptProperties();
    const key = props.getProperty("DRIVE_KEY");
    const folderId = props.getProperty("FOLDER_ID");
    if (!key || !folderId || !e.postData || e.postData.length > 24000) return reply(false);
    const request = JSON.parse(e.postData.contents);
    if (!sameKey(key, request.clave)) return reply(false);
    const folder = DriveApp.getFolderById(folderId);
    if (request.op === "ping") return reply(true, {carpeta: folder.getName()});
    if (request.op === "read") {
      return reply(true, {
        politica: JSON.parse(file(folder, "politicas.json").getBlob().getDataAsString("UTF-8")),
        decision: JSON.parse(file(folder, "decision.json").getBlob().getDataAsString("UTF-8"))
      });
    }
    lock = LockService.getScriptLock();
    if (!lock.tryLock(5000)) return reply(false);
    if (request.op === "init") {
      const files = request.archivos;
      for (const name of ["agente.md", "politicas.json", "memoria.jsonl", "decision.json"]) {
        if (typeof files[name] !== "string") return reply(false);
        if (!folder.getFilesByName(name).hasNext()) folder.createFile(name, files[name], MimeType.PLAIN_TEXT);
      }
      if (!folder.getFoldersByName("informes").hasNext()) folder.createFolder("informes");
      return reply(true);
    }
    if (request.op === "decision") {
      const item = request.decision;
      if (!item || !/^[0-9a-f]{24}$/.test(item.id)) return reply(false);
      const now = Date.now();
      const created = Date.parse(item.creado);
      const expires = Date.parse(item.expira);
      if (!(created <= now + 2000 && expires > now && expires - created <= 120000)) return reply(false);
      const target = file(folder, "decision.json");
      const previous = JSON.parse(target.getBlob().getDataAsString("UTF-8"));
      if (!previous || (previous.id !== item.id && Date.parse(previous.creado) < created)) {
        target.setContent(JSON.stringify(item));
      }
      return reply(true);
    }
    if (request.op === "report") {
      const item = request.informe;
      if (!item || !/^eq[A-Za-z0-9]{1,12}-\d{8}T\d{2}Z-[0-9a-f]{24}$/.test(item.id)) return reply(false);
      const reports = folder.getFoldersByName("informes").next();
      const name = item.id + ".json";
      if (!reports.getFilesByName(name).hasNext()) {
        reports.createFile(name, JSON.stringify(item, null, 2), MimeType.PLAIN_TEXT);
      }
      const memory = file(folder, "memoria.jsonl");
      const content = memory.getBlob().getDataAsString("UTF-8");
      const row = JSON.stringify({id: item.id, resultado: item.resultado, acierto: item.acierto,
                                  error_cm: item.error_cm});
      if (!content.split("\n").some(line => line && JSON.parse(line).id === item.id)) {
        memory.setContent(content + (content && !content.endsWith("\n") ? "\n" : "") + row + "\n");
      }
      return reply(true);
    }
    return reply(false);
  } catch (_) {
    return reply(false);
  } finally {
    if (lock && lock.hasLock()) lock.releaseLock();
  }
}

function file(folder, name) {
  const found = folder.getFilesByName(name);
  if (!found.hasNext()) throw new Error("Archivo ausente");
  const result = found.next();
  if (found.hasNext()) throw new Error("Nombre de archivo ambiguo");
  return result;
}

function sameKey(expected, actual) {
  if (typeof actual !== "string" || expected.length !== actual.length) return false;
  let difference = 0;
  for (let i = 0; i < expected.length; i++) difference |= expected.charCodeAt(i) ^ actual.charCodeAt(i);
  return difference === 0;
}

function reply(ok, data = null) {
  return ContentService.createTextOutput(JSON.stringify({ok, data})).setMimeType(ContentService.MimeType.JSON);
}
