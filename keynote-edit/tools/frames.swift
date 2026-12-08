// swift frames.swift <movie> <count> <start s> <end s> <outdir>
// Writes <outdir>/fNN.png (640 px wide), evenly spaced from start to end, exact frames.
import AVFoundation
import AppKit
let a = CommandLine.arguments
guard a.count == 6 else { print("usage: frames.swift <movie> <count> <start> <end> <outdir>"); exit(2) }
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let dur = CMTimeGetSeconds(asset.duration)
print("duration", dur)
let g = AVAssetImageGenerator(asset: asset)
g.requestedTimeToleranceBefore = .zero; g.requestedTimeToleranceAfter = .zero
g.maximumSize = CGSize(width: 640, height: 360)
let n = max(Int(a[2])!, 2), t0 = Double(a[3])!, t1 = min(Double(a[4])!, dur - 0.01)
for i in 0..<n {
  let t = t0 + (t1 - t0) * Double(i) / Double(n - 1)
  if let cg = try? g.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil),
     let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) {
    let p = a[5] + String(format: "/f%02d.png", i)
    try? png.write(to: URL(fileURLWithPath: p)); print(String(format: "%@ %.2fs", p, t))
  }
}
