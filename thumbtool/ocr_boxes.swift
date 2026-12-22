import Vision; import AppKit
// usage: ocr <img>...  -> prints file \t x y w h (normalized, origin top-left) \t text
for p in CommandLine.arguments.dropFirst() {
  guard let img = NSImage(contentsOfFile: p), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
  let r = VNRecognizeTextRequest(); r.recognitionLanguages = ["ja-JP","en-US"]; r.recognitionLevel = .accurate
  try? VNImageRequestHandler(cgImage: cg).perform([r])
  for o in r.results ?? [] { if let t = o.topCandidates(1).first, t.confidence > 0.1 { let b=o.boundingBox
    print("\(p)\t\(String(format:"%.3f %.3f %.3f %.3f",b.minX,1-b.maxY,b.width,b.height))\t\(t.string)") } }
}
