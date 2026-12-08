// winspace: find a window's Space and move a window to a Space (private SkyLight calls).
//   winspace spaces <windowID>          -> space ids the window is on
//   winspace move <windowID> <spaceID>  -> move it (tries two methods), prints result
//   winspace find <pid> <x> <y> <w> <h> -> window id of pid's layer-0 window with those bounds
import Foundation
import CoreGraphics
let h = dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight", RTLD_NOW)!
func sym<T>(_ n: String, _ t: T.Type) -> T? { guard let p = dlsym(h, n) else { return nil }; return unsafeBitCast(p, to: t) }
typealias ConnFn = @convention(c) () -> Int32
typealias SpacesForWinFn = @convention(c) (Int32, Int32, CFArray) -> Unmanaged<CFArray>?
typealias MoveFn = @convention(c) (Int32, CFArray, UInt64) -> Void
typealias CompatFn = @convention(c) (Int32, UInt64, Int32) -> Int32
typealias ListWSFn = @convention(c) (Int32, UnsafeMutablePointer<UInt32>, Int32, Int32) -> Int32
let cid = sym("SLSMainConnectionID", ConnFn.self)!()
func spaces(_ wid: UInt32) -> [UInt64] {
  guard let f = sym("SLSCopySpacesForWindows", SpacesForWinFn.self),
        let a = f(cid, 0x7, [wid] as CFArray)?.takeRetainedValue() as? [NSNumber] else { return [] }
  return a.map { $0.uint64Value }
}
let args = CommandLine.arguments
switch args.count > 1 ? args[1] : "" {
case "spaces":
  print(spaces(UInt32(args[2])!).map(String.init).joined(separator: " "))
case "move":
  var wid = UInt32(args[2])!; let sid = UInt64(args[3])!
  if spaces(wid) == [sid] { print("already"); exit(0) }
  sym("SLSMoveWindowsToManagedSpace", MoveFn.self)?(cid, [wid] as CFArray, sid)
  usleep(100_000)
  if spaces(wid) == [sid] { print("moved (direct)"); exit(0) }
  if let setc = sym("SLSSpaceSetCompatID", CompatFn.self), let lw = sym("SLSSetWindowListWorkspace", ListWSFn.self) {
    let tag: Int32 = 0x79616265
    _ = setc(cid, sid, tag); _ = lw(cid, &wid, 1, tag); _ = setc(cid, sid, 0)
    usleep(100_000)
    if spaces(wid) == [sid] { print("moved (compat)"); exit(0) }
  }
  print("FAILED; window is on \(spaces(wid))"); exit(1)
case "find":
  let pid = Int(args[2])!; let want = args[3...6].map { Double($0)! }
  let wins = CGWindowListCopyWindowInfo([.optionAll], kCGNullWindowID) as! [[String: Any]]
  for w in wins where (w[kCGWindowOwnerPID as String] as? Int) == pid && (w[kCGWindowLayer as String] as? Int) == 0 {
    let b = w[kCGWindowBounds as String] as! [String: Double]
    if abs(b["X"]! - want[0]) < 2 && abs(b["Y"]! - want[1]) < 2 && abs(b["Width"]! - want[2]) < 2 && abs(b["Height"]! - want[3]) < 2 {
      print(w[kCGWindowNumber as String]!); exit(0)
    }
  }
  exit(1)
default:
  print("usage: winspace spaces <wid> | move <wid> <sid> | find <pid> x y w h"); exit(2)
}
