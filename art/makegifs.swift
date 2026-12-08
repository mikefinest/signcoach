// Builds a looping animated GIF per fingerspelling letter / number from still hand drawings.
// usage: swift makegifs.swift <source_dir> <out_dir> [only-key ...]
// Each GIF: the character in a soft circle on the left, the hand on the right moving into place.
// J and Z trace their motion with a drawn trail; 10 shakes.
import AppKit
import ImageIO
import UniformTypeIdentifiers

let W = 640, H = 356                       // matches the 480x267 aspect of the other lesson GIFs
let accent = NSColor(srgbRed: 0x0a/255, green: 0x72/255, blue: 0xe8/255, alpha: 1)
let tint = NSColor(srgbRed: 0xea/255, green: 0xf3/255, blue: 0xfe/255, alpha: 1)
let glyphCenter = CGPoint(x: 172, y: CGFloat(H) / 2)
let handCenter = CGPoint(x: 452, y: CGFloat(H) / 2)

enum Motion { case pop, shake, trace(tip: CGPoint, path: [CGPoint], rotStart: CGFloat, rotEnd: CGFloat) }
struct Spec { let key: String; let label: String; let src: String; let fitH: CGFloat; var mask: [CGPoint] = []; var motion: Motion = .pop }

// Normalised image coords (0..1, y down) for masks and fingertips.
var specs: [Spec] = "ABCDEFGHIKLMNOPQRSTUVWXY".map { c in
    Spec(key: "letter-\(c.lowercased())", label: String(c), src: "\(c)", fitH: 300)
}
// J: pinky traces a J (down, then hooks up to the right). The drawing's own arrow is masked out.
specs.append(Spec(key: "letter-j", label: "J", src: "J", fitH: 215,
    mask: [CGPoint(x: 0, y: 0.26), CGPoint(x: 0.13, y: 0.30), CGPoint(x: 0.25, y: 0.42), CGPoint(x: 0.36, y: 0.58),
           CGPoint(x: 0.40, y: 0.75), CGPoint(x: 0.36, y: 1.0), CGPoint(x: 0, y: 1.0)],
    motion: .trace(tip: CGPoint(x: 0.09, y: 0.155), path: jPath(), rotStart: -0.55, rotEnd: 0)))
// Z: index finger traces a Z. The drawing's own Z arrow is masked out.
specs.append(Spec(key: "letter-z", label: "Z", src: "Z", fitH: 235,
    mask: [CGPoint(x: 0, y: 0), CGPoint(x: 0.53, y: 0), CGPoint(x: 0.49, y: 0.13), CGPoint(x: 0.48, y: 0.27), CGPoint(x: 0, y: 0.27)],
    motion: .trace(tip: CGPoint(x: 0.565, y: 0.205), path: zPath(), rotStart: 0.06, rotEnd: -0.04)))
specs += (1...9).map { Spec(key: "number-\($0)", label: "\($0)", src: "\($0)", fitH: 300) }
// 10 is the A handshape (thumbs up) with a shake.
specs.append(Spec(key: "number-10", label: "10", src: "A", fitH: 290, motion: .shake))

// Fingertip paths in canvas points (y up), ending where the hand rests.
func jPath() -> [CGPoint] {
    var pts: [CGPoint] = []
    let start = CGPoint(x: 350, y: 330), turn = CGPoint(x: 350, y: 215)
    for i in 0...16 { let t = CGFloat(i) / 16; pts.append(CGPoint(x: start.x, y: start.y + (turn.y - start.y) * t)) }
    let c = CGPoint(x: 378, y: 215), r: CGFloat = 28
    for i in 1...20 { let a = CGFloat.pi + CGFloat(i) / 20 * (CGFloat.pi * 1.12); pts.append(CGPoint(x: c.x + r * cos(a), y: c.y + r * sin(a))) }
    return pts
}
func zPath() -> [CGPoint] {
    let corners = [CGPoint(x: 395, y: 298), CGPoint(x: 495, y: 298), CGPoint(x: 395, y: 218), CGPoint(x: 495, y: 218)]
    var pts: [CGPoint] = [corners[0]]
    for k in 1..<corners.count { for i in 1...12 { let t = CGFloat(i) / 12
        pts.append(CGPoint(x: corners[k-1].x + (corners[k].x - corners[k-1].x) * t, y: corners[k-1].y + (corners[k].y - corners[k-1].y) * t)) } }
    return pts
}

// ------------------------------------------------------------------ helpers
func easeOutCubic(_ p: CGFloat) -> CGFloat { 1 - pow(1 - p, 3) }
func easeOutBack(_ p: CGFloat) -> CGFloat { let c1: CGFloat = 1.4, c3 = c1 + 1; return 1 + c3 * pow(p - 1, 3) + c1 * pow(p - 1, 2) }
func easeInOut(_ p: CGFloat) -> CGFloat { p < 0.5 ? 4 * p * p * p : 1 - pow(-2 * p + 2, 3) / 2 }

func newContext() -> CGContext {
    let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.interpolationQuality = .high
    return ctx
}

/// Rasterise a drawing at the given height, with an optional erase mask (normalised, y down).
func rasterise(_ path: String, fitH: CGFloat, mask: [CGPoint]) -> CGImage {
    let img = NSImage(contentsOfFile: path)!
    let maxW: CGFloat = 270                   // keeps wide hands (G, H, P, Y) clear of the letter circle
    let h = min(fitH, (maxW * img.size.height / img.size.width).rounded()), w = (img.size.width / img.size.height * h).rounded()
    let ctx = CGContext(data: nil, width: Int(w), height: Int(h), bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.interpolationQuality = .high
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    img.draw(in: NSRect(x: 0, y: 0, width: w, height: h))
    NSGraphicsContext.restoreGraphicsState()
    if !mask.isEmpty {
        ctx.setBlendMode(.clear)
        ctx.beginPath()
        for (i, p) in mask.enumerated() {
            let q = CGPoint(x: p.x * w, y: h - p.y * h)
            i == 0 ? ctx.move(to: q) : ctx.addLine(to: q)
        }
        ctx.closePath(); ctx.fillPath()
        // JPEG/opaque sources: paint the erased area white again.
        ctx.setBlendMode(.normal)
    }
    return ctx.makeImage()!
}

func drawBackground(_ ctx: CGContext, label: String) {
    ctx.setFillColor(NSColor.white.cgColor); ctx.fill(CGRect(x: 0, y: 0, width: W, height: H))
    ctx.setFillColor(tint.cgColor)
    ctx.fillEllipse(in: CGRect(x: glyphCenter.x - 118, y: glyphCenter.y - 118, width: 236, height: 236))
    let base = NSFont.systemFont(ofSize: label.count > 1 ? 136 : 168, weight: .heavy)
    let font = NSFont(descriptor: base.fontDescriptor.withDesign(.rounded) ?? base.fontDescriptor, size: base.pointSize) ?? base
    let s = NSAttributedString(string: label, attributes: [.font: font, .foregroundColor: accent])
    let b = s.size()
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    s.draw(at: NSPoint(x: glyphCenter.x - b.width / 2, y: glyphCenter.y - b.height / 2 + font.descender / 2))
    NSGraphicsContext.restoreGraphicsState()
}

/// Draw the hand with its pivot at `at`, rotated about the pivot.
func drawHand(_ ctx: CGContext, _ img: CGImage, pivotInImage: CGPoint, at: CGPoint, rot: CGFloat, scale: CGFloat, alpha: CGFloat) {
    guard alpha > 0.001 else { return }
    let w = CGFloat(img.width), h = CGFloat(img.height)
    ctx.saveGState()
    ctx.setAlpha(alpha)
    ctx.setBlendMode(.multiply)               // white paper areas disappear
    ctx.translateBy(x: at.x, y: at.y)
    ctx.rotate(by: rot)
    ctx.scaleBy(x: scale, y: scale)
    ctx.draw(img, in: CGRect(x: -pivotInImage.x, y: -pivotInImage.y, width: w, height: h))
    ctx.restoreGState()
}

func drawTrail(_ ctx: CGContext, _ pts: ArraySlice<CGPoint>, alpha: CGFloat) {
    guard pts.count > 1, alpha > 0.001 else { return }
    ctx.saveGState()
    ctx.setStrokeColor(accent.withAlphaComponent(0.85 * alpha).cgColor)
    ctx.setLineWidth(9); ctx.setLineCap(.round); ctx.setLineJoin(.round)
    ctx.beginPath(); ctx.move(to: pts.first!); for p in pts.dropFirst() { ctx.addLine(to: p) }
    ctx.strokePath()
    ctx.restoreGState()
}

func writeGIF(_ frames: [(CGImage, Double)], to url: URL) {
    let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.gif.identifier as CFString, frames.count, nil)!
    CGImageDestinationSetProperties(dest, [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFLoopCount: 0]] as CFDictionary)
    for (img, d) in frames {
        CGImageDestinationAddImage(dest, img, [kCGImagePropertyGIFDictionary:
            [kCGImagePropertyGIFDelayTime: d, kCGImagePropertyGIFUnclampedDelayTime: d]] as CFDictionary)
    }
    precondition(CGImageDestinationFinalize(dest), "could not write \(url.path)")
}

// ------------------------------------------------------------------ build
let args = CommandLine.arguments
let srcDir = args[1], outDir = args[2], only = Set(args.dropFirst(3))
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
let files = try! FileManager.default.contentsOfDirectory(atPath: srcDir)

for spec in specs where only.isEmpty || only.contains(spec.key) {
    let file = files.first { $0.split(separator: ".").first.map(String.init) == spec.src }!
    let hand = rasterise(srcDir + "/" + file, fitH: spec.fitH, mask: spec.mask)
    let hw = CGFloat(hand.width), hh = CGFloat(hand.height)
    var frames: [(CGImage, Double)] = []
    func frame(_ delay: Double, _ draw: (CGContext) -> Void) {
        let ctx = newContext(); drawBackground(ctx, label: spec.label); draw(ctx); frames.append((ctx.makeImage()!, delay))
    }
    let wrist = CGPoint(x: hw / 2, y: hh * 0.12)                  // pivot near the wrist
    let rest = CGPoint(x: handCenter.x, y: handCenter.y - hh / 2 + hh * 0.12)

    switch spec.motion {
    case .pop, .shake:
        for i in 0..<10 {                                          // rise into place
            let p = CGFloat(i) / 9
            frame(0.05) { drawHand($0, hand, pivotInImage: wrist,
                                   at: CGPoint(x: rest.x, y: rest.y - (1 - easeOutCubic(p)) * 46),
                                   rot: (1 - easeOutCubic(p)) * 0.14, scale: 0.86 + 0.14 * easeOutBack(p), alpha: min(1, p * 1.8)) }
        }
        if case .shake = spec.motion {
            frame(0.35) { drawHand($0, hand, pivotInImage: wrist, at: rest, rot: 0, scale: 1, alpha: 1) }
            for a in [0.2, 0.0, -0.2, 0.0, 0.2, 0.0, -0.2, 0.0] as [CGFloat] {
                frame(0.06) { drawHand($0, hand, pivotInImage: wrist, at: rest, rot: a, scale: 1, alpha: 1) }
            }
            frame(1.3) { drawHand($0, hand, pivotInImage: wrist, at: rest, rot: 0, scale: 1, alpha: 1) }
        } else {
            frame(1.8) { drawHand($0, hand, pivotInImage: wrist, at: rest, rot: 0, scale: 1, alpha: 1) }
        }
        for j in 0..<5 {                                           // fade away
            let q = CGFloat(j + 1) / 5
            frame(0.05) { drawHand($0, hand, pivotInImage: wrist, at: CGPoint(x: rest.x, y: rest.y - q * 20),
                                   rot: 0, scale: 1 - 0.04 * q, alpha: 1 - q) }
        }
        frame(0.15) { _ in }

    case let .trace(tipN, path, rotStart, rotEnd):
        let tip = CGPoint(x: tipN.x * hw, y: hh - tipN.y * hh)
        for i in 0..<6 {                                           // appear at the start of the stroke
            let p = CGFloat(i + 1) / 6
            frame(0.05) { drawHand($0, hand, pivotInImage: tip, at: path[0], rot: rotStart, scale: 0.94 + 0.06 * p, alpha: p) }
        }
        frame(0.3) { drawHand($0, hand, pivotInImage: tip, at: path[0], rot: rotStart, scale: 1, alpha: 1) }
        let steps = 24
        for s in 1...steps {                                       // trace the letter
            let e = easeInOut(CGFloat(s) / CGFloat(steps))
            let k = Int((e * CGFloat(path.count - 1)).rounded())
            frame(0.05) {
                drawTrail($0, path[0...k], alpha: 1)
                drawHand($0, hand, pivotInImage: tip, at: path[k], rot: rotStart + (rotEnd - rotStart) * e, scale: 1, alpha: 1)
            }
        }
        frame(1.3) { drawTrail($0, path[...], alpha: 1); drawHand($0, hand, pivotInImage: tip, at: path.last!, rot: rotEnd, scale: 1, alpha: 1) }
        for j in 0..<5 {
            let q = CGFloat(j + 1) / 5
            frame(0.05) { drawTrail($0, path[...], alpha: 1 - q); drawHand($0, hand, pivotInImage: tip, at: path.last!, rot: rotEnd, scale: 1, alpha: 1 - q) }
        }
        frame(0.15) { _ in }
    }

    let url = URL(fileURLWithPath: outDir + "/" + spec.key + ".gif")
    writeGIF(frames, to: url)
    let kb = ((try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int) ?? 0) / 1024
    print(spec.key, frames.count, "frames", kb, "KB")
}
