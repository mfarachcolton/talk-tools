// kn-bridge.js — persistent Keynote automation server (JXA). Started by `kn`; don't run by hand.
// Keeps one Apple Event connection to Keynote open, so each request costs a few ms
// instead of ~150 ms for a fresh osascript.
//
// Protocol (named pipes in $KN_BRIDGE_DIR): the client writes one line "<lang> <base64 code>"
// to `in` and closes it; the server writes one line "<ok|err> <ms> <base64 text>" to `out`.
//   lang js: code is evaluated as JavaScript with K = Keynote (see KEYNOTE_ID), doc() = front
//            document, SE = Application("System Events"), as(src) = run AppleScript.
//            Result: strings as-is, everything else JSON (object specifiers as display strings).
//   lang as: code is compiled and run as AppleScript; result printed like osascript does
//            (lists flattened with ", "; object references show as «object reference», so
//            return properties or text, not references).
//   lang quit: stop the server.
ObjC.import('Foundation');

const DIR = $.NSProcessInfo.processInfo.environment.objectForKey('KN_BRIDGE_DIR').js;
const IN = DIR + '/in', OUT = DIR + '/out';
// Which Keynote: $KEYNOTE_ID, default Keynote Creator Studio (com.apple.Keynote, Keynote 16).
// The old Keynote 14.5 is com.apple.iWork.Keynote. Both apps are called "Keynote", so every
// mention of the app by name in submitted code is rewritten to this bundle id.
const KID_ENV = $.NSProcessInfo.processInfo.environment.objectForKey('KEYNOTE_ID');
const KEYNOTE_ID = (KID_ENV && KID_ENV.js) ? KID_ENV.js : 'com.apple.Keynote';
const K = Application(KEYNOTE_ID);
const SE = Application('System Events');
function doc() { return K.documents[0]; }
function pin(src) {
  return src
    .replace(/application\s+"Keynote"/g, 'application id "' + KEYNOTE_ID + '"')
    .replace(/Application\(\s*(['"])Keynote\1\s*\)/g, "Application('" + KEYNOTE_ID + "')");
}

const UTF8 = $.NSUTF8StringEncoding;
function b64dec(s) { return $.NSString.alloc.initWithDataEncoding($.NSData.alloc.initWithBase64EncodedStringOptions(s, 0), UTF8).js; }
function b64enc(s) { return $(s).dataUsingEncoding(UTF8).base64EncodedStringWithOptions(0).js; }
function readRequest() {
  const fh = $.NSFileHandle.fileHandleForReadingAtPath(IN);   // blocks until a client opens the pipe
  const d = fh.readDataToEndOfFile;
  fh.closeFile;
  return $.NSString.alloc.initWithDataEncoding(d, UTF8).js;
}
function writeResponse(line) {
  const fh = $.NSFileHandle.fileHandleForWritingAtPath(OUT);  // blocks until the client opens it
  fh.writeData($(line + '\n').dataUsingEncoding(UTF8));
  fh.closeFile;
}

// AppleScript runs through NSAppleScript (OSAKit's OSAScript hangs inside osascript).
function fourcc(n) { return String.fromCharCode((n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255); }
function descText(d, top) {
  if (!d || d.isNil()) return '';
  const t = fourcc(d.descriptorType);
  if (t === 'list') {
    const parts = [];
    for (let i = 1; i <= d.numberOfItems; i++) parts.push(descText(d.descriptorAtIndex(i), false));
    return top ? parts.join(', ') : '{' + parts.join(', ') + '}';
  }
  if (t === 'long' || t === 'shor') return String(d.int32Value);
  if (t === 'doub' || t === 'sing') return String(d.coerceToDescriptorType(0x646f7562).doubleValue);
  if (t === 'true') return 'true';
  if (t === 'fals') return 'false';
  if (t === 'bool') return d.booleanValue ? 'true' : 'false';
  if (t === 'null' || t === 'msng') return 'missing value';
  if (t === 'type' || t === 'enum') { const c = fourcc(d.typeCodeValue); return c === 'msng' ? 'missing value' : '«' + c + '»'; }
  if (t === 'obj ') return '«object reference»';
  const s = d.stringValue;
  return s && !s.isNil() ? s.js : '«' + t + '»';
}
// Reading NSAppleScript's error dictionary segfaults JXA, so no error pointer is passed;
// on failure the source is rerun once through /usr/bin/osascript for the real message.
function osascriptError(src) {
  const tmp = $.NSTemporaryDirectory().js + 'kn-bridge-err-' + Date.now() + '.applescript';
  $(src).writeToFileAtomicallyEncodingError(tmp, true, UTF8, null);
  const task = $.NSTask.alloc.init;
  const pipe = $.NSPipe.pipe;
  task.launchPath = '/usr/bin/osascript';
  task.arguments = $([tmp]);
  task.standardOutput = $.NSPipe.pipe;
  task.standardError = pipe;
  task.launch; task.waitUntilExit;
  const msg = $.NSString.alloc.initWithDataEncoding(pipe.fileHandleForReading.readDataToEndOfFile, UTF8).js.trim();
  $.NSFileManager.defaultManager.removeItemAtPathError(tmp, null);
  return (msg || 'AppleScript failed').split(tmp).join('applescript');
}
function as(src) {
  const script = $.NSAppleScript.alloc.initWithSource(src);
  const r = script.executeAndReturnError(null);
  if (!r || r.isNil()) throw new Error(osascriptError(src));
  return descText(r, true);
}

function show(v) {
  if (v === undefined) return '';
  if (typeof v === 'string') return v;
  return JSON.stringify(v, function (k, x) {
    if (typeof x === 'function') { try { return Automation.getDisplayString(x); } catch (e) { return String(x); } }
    return x;
  });
}

function evalJS(code) { return eval(code); }   // direct eval: sees K, doc, SE, as

while (true) {
  const req = readRequest().trim();
  if (!req) continue;
  const sp = req.indexOf(' ');
  const lang = sp < 0 ? req : req.slice(0, sp);
  const code = sp < 0 ? '' : pin(b64dec(req.slice(sp + 1)));
  if (lang === 'quit') { writeResponse('ok 0 ' + b64enc('bye')); break; }
  const t0 = Date.now();
  let status = 'ok', text;
  try { text = lang === 'as' ? as(code) : show(evalJS(code)); }
  catch (e) { status = 'err'; text = String(e && e.message ? e.message : e); }
  writeResponse(status + ' ' + (Date.now() - t0) + ' ' + b64enc(text || ''));
}
