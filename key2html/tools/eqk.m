// eqk: draw LaTeX equations with Keynote's own equation engine (EquationKit, inside Keynote Creator Studio), without running Keynote.
// The drawing is the same PDF Keynote itself makes for an equation (same fonts, layout and tight box).
//
//   eqk OUT.pdf FONT SIZE '#RRGGBB' 'LATEX' [TEXTSIZE]
//   eqk --batch        lines on stdin: OUT.pdf <tab> FONT <tab> SIZE <tab> TEXTSIZE <tab> #RRGGBB <tab> LATEX
//
// FONT is the font of \text{...} (the words around the equation), SIZE the math size in pt, TEXTSIZE the size of \text{...}
// (default SIZE). Prints one JSON line per equation: page width/height of the PDF (pt) and depth = how far the drawing reaches
// below the baseline (pt), or {"error": ...}.
//
// Build: clang -fobjc-arc -framework Foundation -framework CoreGraphics \
//          -Wl,-rpath,"/Applications/Keynote Creator Studio.app/Contents/Frameworks" eqk.m -o eqk
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <objc/runtime.h>
#import <objc/message.h>
#include <dlfcn.h>

static NSString *const KEYNOTE = @"/Applications/Keynote Creator Studio.app";

// What EquationKit asks of the text around an equation.
@interface EqkContext : NSObject
@property (copy) NSString *fontName;
@property double fontSize, textSize;
@property CGColorRef color;
@end
@implementation EqkContext
- (double)baseFontSize { return self.fontSize; }
- (NSString *)baseFontName { return self.fontName; }
- (CGColorRef)baseFontColor { return self.color; }
- (double)textMacroFontSize { return self.textSize; }
- (BOOL)useBaseFontForLineHeight { return NO; }
- (CGSize)containerSize { return CGSizeMake(100000, 100000); }
@end

// EquationKit reads its operator dictionary and default environment from the main bundle: point that at Keynote.
static NSBundle *KN;
@implementation NSBundle (EqkMain)
+ (NSBundle *)eqk_mainBundle { return KN; }
@end

static id ENV;

static NSString *json(NSString *s) {
    NSData *d = [NSJSONSerialization dataWithJSONObject:@[s] options:0 error:nil];
    NSString *a = [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding];
    return [a substringWithRange:NSMakeRange(1, a.length - 2)];
}

static void draw(NSString *out, NSString *font, double size, double textSize, NSString *hex, NSString *src) {
    @autoreleasepool {
        NSError *err = nil;
        id eq = ((id (*)(id, SEL, id, int, id, NSError **))objc_msgSend)(objc_getClass("EQKitEquation"),
                    sel_registerName("equationWithString:format:environment:error:"), src, 2 /* LaTeX */, ENV, &err);
        if (!eq) { printf("{\"error\": %s}\n", json(err ? err.localizedDescription : @"not understood").UTF8String); return; }
        unsigned rgb = 0; sscanf(hex.UTF8String + ([hex hasPrefix:@"#"] ? 1 : 0), "%x", &rgb);
        EqkContext *c = [EqkContext new];
        c.fontName = font; c.fontSize = size; c.textSize = textSize > 0 ? textSize : size;
        CGColorSpaceRef cs = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGFloat comp[4] = {((rgb >> 16) & 255) / 255.0, ((rgb >> 8) & 255) / 255.0, (rgb & 255) / 255.0, 1};
        c.color = CGColorCreate(cs, comp); CGColorSpaceRelease(cs);
        id lay = ((id (*)(id, SEL))objc_msgSend)(eq, sel_registerName("newLayout"));
        ((BOOL (*)(id, SEL, id))objc_msgSend)(lay, sel_registerName("layoutWithContext:"), c);    // its answer is NO even when the layout is fine
        CGRect ink = ((CGRect (*)(id, SEL))objc_msgSend)(lay, sel_registerName("erasableBounds"));
        NSData *pdf = ((id (*)(id, SEL, id, id, id, BOOL))objc_msgSend)(eq, sel_registerName("pdfDataWithLayout:layoutContext:sourceString:tightFit:"), lay, c, src, YES);
        if (!pdf || ![pdf writeToFile:out atomically:YES]) { printf("{\"error\": \"no drawing\"}\n"); return; }
        CGDataProviderRef dp = CGDataProviderCreateWithCFData((__bridge CFDataRef)pdf);
        CGPDFDocumentRef doc = CGPDFDocumentCreateWithProvider(dp);
        CGRect mb = CGPDFPageGetBoxRect(CGPDFDocumentGetPage(doc, 1), kCGPDFMediaBox);
        CGPDFDocumentRelease(doc); CGDataProviderRelease(dp); CGColorRelease(c.color);
        printf("{\"w\": %.4f, \"h\": %.4f, \"depth\": %.4f}\n", mb.size.width, mb.size.height, ink.origin.y + ink.size.height);
    }
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    KN = [NSBundle bundleWithPath:KEYNOTE];
    if (!KN || !dlopen([KEYNOTE stringByAppendingString:@"/Contents/Frameworks/EquationKit.framework/EquationKit"].UTF8String, RTLD_NOW)) {
        fprintf(stderr, "eqk: Keynote Creator Studio's equation engine is not available (%s)\n", dlerror()); return 1; }
    method_exchangeImplementations(class_getClassMethod([NSBundle class], @selector(mainBundle)), class_getClassMethod([NSBundle class], @selector(eqk_mainBundle)));
    ENV = ((id (*)(id, SEL))objc_msgSend)(objc_getClass("EQKitEnvironment"), sel_registerName("defaultEnvironment"));
    if (argc == 2 && !strcmp(argv[1], "--batch")) {
        char *line = NULL; size_t cap = 0; ssize_t n;
        while ((n = getline(&line, &cap, stdin)) > 0) {
            NSString *l = [[NSString stringWithUTF8String:line] stringByTrimmingCharactersInSet:[NSCharacterSet newlineCharacterSet]];
            NSArray *f = [l componentsSeparatedByString:@"\t"];
            if (f.count < 6) { printf("{\"error\": \"bad line\"}\n"); continue; }
            NSString *tex = [[f subarrayWithRange:NSMakeRange(5, f.count - 5)] componentsJoinedByString:@"\t"];
            draw(f[0], f[1], [f[2] doubleValue], [f[3] doubleValue], f[4], tex);
        }
        return 0;
    }
    if (argc != 6 && argc != 7) { fprintf(stderr, "usage: eqk OUT.pdf FONT SIZE #RRGGBB LATEX [TEXTSIZE]  |  eqk --batch\n"); return 2; }
    draw([NSString stringWithUTF8String:argv[1]], [NSString stringWithUTF8String:argv[2]], atof(argv[3]), argc == 7 ? atof(argv[6]) : 0,
         [NSString stringWithUTF8String:argv[4]], [NSString stringWithUTF8String:argv[5]]);
    return 0;
}
