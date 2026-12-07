// glARsses - virtual screen effect for gamescope (independent implementation).
// Draws the game as a flat or curved screen placed in space. Head pose comes from the
// glARsses driver through gamescope's runtime uniforms.
// Self-contained: no ReShade.fxh needed (so it works without Breezy/XR Gaming installed).
texture XRI_BackBufferTex : COLOR;
sampler XRI_BackBuffer { Texture = XRI_BackBufferTex; };

void XRI_FullscreenVS(in uint id : SV_VertexID, out float4 position : SV_Position, out float2 texcoord : TEXCOORD)
{
    texcoord.x = (id == 2) ? 2.0 : 0.0;
    texcoord.y = (id == 1) ? 2.0 : 0.0;
    position = float4(texcoord * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

// head->anchor rotation quaternion (w, x, y, z); head frame: x right, y up, z backward
uniform float4 xri_pose < source = "xri_pose"; defaultValue = float4(1.0, 0.0, 0.0, 0.0); >;
// x = tan(half horizontal FOV of the glasses), y = tan(half vertical FOV)
uniform float2 xri_fov < source = "xri_fov"; defaultValue = float2(0.370, 0.208); >;
// x = screen scale (1 = same size as without the effect), y = enabled (0 = pass-through)
uniform float2 xri_screen < source = "xri_screen"; defaultValue = float2(1.0, 0.0); >;
// x = output (glasses) aspect ratio, y = curved (1) or flat (0)
uniform float2 xri_output < source = "xri_output"; defaultValue = float2(1.7778, 0.0); >;
// 1 = draw an outline around the virtual screen (setup / debugging)
uniform float xri_debug < source = "xri_debug"; defaultValue = 0.0; >;
// mouse cursor drawn on the virtual screen (gamescope's own cursor is drawn at the unmoved
// full-screen position, so it doesn't line up with the virtual screen):
// mousepoint = cursor hotspot in the game window's pixels (the same coordinates clicks use)
uniform int2 xri_mouse < source = "mousepoint"; >;
// x = draw it (1/0), y = size multiplier
uniform float2 xri_cursor < source = "xri_cursor"; defaultValue = float2(0.0, 1.0); >;

// The game's own cursor picture (captured by the cursor helper): up to 32x32 premultiplied
// RGBA8 pixels, row stride 32, packed 3 bytes per float (exact up to 2^24) into 86 float4x4
// values, because gamescope passes runtime values to effects only as up to 16 floats each.
uniform float4x4 xri_ci0 < source = "xri_ci0"; >;
uniform float4x4 xri_ci1 < source = "xri_ci1"; >;
uniform float4x4 xri_ci2 < source = "xri_ci2"; >;
uniform float4x4 xri_ci3 < source = "xri_ci3"; >;
uniform float4x4 xri_ci4 < source = "xri_ci4"; >;
uniform float4x4 xri_ci5 < source = "xri_ci5"; >;
uniform float4x4 xri_ci6 < source = "xri_ci6"; >;
uniform float4x4 xri_ci7 < source = "xri_ci7"; >;
uniform float4x4 xri_ci8 < source = "xri_ci8"; >;
uniform float4x4 xri_ci9 < source = "xri_ci9"; >;
uniform float4x4 xri_ci10 < source = "xri_ci10"; >;
uniform float4x4 xri_ci11 < source = "xri_ci11"; >;
uniform float4x4 xri_ci12 < source = "xri_ci12"; >;
uniform float4x4 xri_ci13 < source = "xri_ci13"; >;
uniform float4x4 xri_ci14 < source = "xri_ci14"; >;
uniform float4x4 xri_ci15 < source = "xri_ci15"; >;
uniform float4x4 xri_ci16 < source = "xri_ci16"; >;
uniform float4x4 xri_ci17 < source = "xri_ci17"; >;
uniform float4x4 xri_ci18 < source = "xri_ci18"; >;
uniform float4x4 xri_ci19 < source = "xri_ci19"; >;
uniform float4x4 xri_ci20 < source = "xri_ci20"; >;
uniform float4x4 xri_ci21 < source = "xri_ci21"; >;
uniform float4x4 xri_ci22 < source = "xri_ci22"; >;
uniform float4x4 xri_ci23 < source = "xri_ci23"; >;
uniform float4x4 xri_ci24 < source = "xri_ci24"; >;
uniform float4x4 xri_ci25 < source = "xri_ci25"; >;
uniform float4x4 xri_ci26 < source = "xri_ci26"; >;
uniform float4x4 xri_ci27 < source = "xri_ci27"; >;
uniform float4x4 xri_ci28 < source = "xri_ci28"; >;
uniform float4x4 xri_ci29 < source = "xri_ci29"; >;
uniform float4x4 xri_ci30 < source = "xri_ci30"; >;
uniform float4x4 xri_ci31 < source = "xri_ci31"; >;
uniform float4x4 xri_ci32 < source = "xri_ci32"; >;
uniform float4x4 xri_ci33 < source = "xri_ci33"; >;
uniform float4x4 xri_ci34 < source = "xri_ci34"; >;
uniform float4x4 xri_ci35 < source = "xri_ci35"; >;
uniform float4x4 xri_ci36 < source = "xri_ci36"; >;
uniform float4x4 xri_ci37 < source = "xri_ci37"; >;
uniform float4x4 xri_ci38 < source = "xri_ci38"; >;
uniform float4x4 xri_ci39 < source = "xri_ci39"; >;
uniform float4x4 xri_ci40 < source = "xri_ci40"; >;
uniform float4x4 xri_ci41 < source = "xri_ci41"; >;
uniform float4x4 xri_ci42 < source = "xri_ci42"; >;
uniform float4x4 xri_ci43 < source = "xri_ci43"; >;
uniform float4x4 xri_ci44 < source = "xri_ci44"; >;
uniform float4x4 xri_ci45 < source = "xri_ci45"; >;
uniform float4x4 xri_ci46 < source = "xri_ci46"; >;
uniform float4x4 xri_ci47 < source = "xri_ci47"; >;
uniform float4x4 xri_ci48 < source = "xri_ci48"; >;
uniform float4x4 xri_ci49 < source = "xri_ci49"; >;
uniform float4x4 xri_ci50 < source = "xri_ci50"; >;
uniform float4x4 xri_ci51 < source = "xri_ci51"; >;
uniform float4x4 xri_ci52 < source = "xri_ci52"; >;
uniform float4x4 xri_ci53 < source = "xri_ci53"; >;
uniform float4x4 xri_ci54 < source = "xri_ci54"; >;
uniform float4x4 xri_ci55 < source = "xri_ci55"; >;
uniform float4x4 xri_ci56 < source = "xri_ci56"; >;
uniform float4x4 xri_ci57 < source = "xri_ci57"; >;
uniform float4x4 xri_ci58 < source = "xri_ci58"; >;
uniform float4x4 xri_ci59 < source = "xri_ci59"; >;
uniform float4x4 xri_ci60 < source = "xri_ci60"; >;
uniform float4x4 xri_ci61 < source = "xri_ci61"; >;
uniform float4x4 xri_ci62 < source = "xri_ci62"; >;
uniform float4x4 xri_ci63 < source = "xri_ci63"; >;
uniform float4x4 xri_ci64 < source = "xri_ci64"; >;
uniform float4x4 xri_ci65 < source = "xri_ci65"; >;
uniform float4x4 xri_ci66 < source = "xri_ci66"; >;
uniform float4x4 xri_ci67 < source = "xri_ci67"; >;
uniform float4x4 xri_ci68 < source = "xri_ci68"; >;
uniform float4x4 xri_ci69 < source = "xri_ci69"; >;
uniform float4x4 xri_ci70 < source = "xri_ci70"; >;
uniform float4x4 xri_ci71 < source = "xri_ci71"; >;
uniform float4x4 xri_ci72 < source = "xri_ci72"; >;
uniform float4x4 xri_ci73 < source = "xri_ci73"; >;
uniform float4x4 xri_ci74 < source = "xri_ci74"; >;
uniform float4x4 xri_ci75 < source = "xri_ci75"; >;
uniform float4x4 xri_ci76 < source = "xri_ci76"; >;
uniform float4x4 xri_ci77 < source = "xri_ci77"; >;
uniform float4x4 xri_ci78 < source = "xri_ci78"; >;
uniform float4x4 xri_ci79 < source = "xri_ci79"; >;
uniform float4x4 xri_ci80 < source = "xri_ci80"; >;
uniform float4x4 xri_ci81 < source = "xri_ci81"; >;
uniform float4x4 xri_ci82 < source = "xri_ci82"; >;
uniform float4x4 xri_ci83 < source = "xri_ci83"; >;
uniform float4x4 xri_ci84 < source = "xri_ci84"; >;
uniform float4x4 xri_ci85 < source = "xri_ci85"; >;
// x, y = picture size, z, w = hotspot (in picture pixels)
uniform float4 xri_cimg < source = "xri_cimg"; defaultValue = float4(0.0, 0.0, 0.0, 0.0); >;
// x = picture pixel size in screen pixels (2 when a 64 px cursor was halved), y = picture present
uniform float2 xri_cimg2 < source = "xri_cimg2"; defaultValue = float2(1.0, 0.0); >;

float CursorF(int k)
{
    float4x4 m = xri_ci0;
    switch (k / 16)
    {
        case 1: m = xri_ci1; break;
        case 2: m = xri_ci2; break;
        case 3: m = xri_ci3; break;
        case 4: m = xri_ci4; break;
        case 5: m = xri_ci5; break;
        case 6: m = xri_ci6; break;
        case 7: m = xri_ci7; break;
        case 8: m = xri_ci8; break;
        case 9: m = xri_ci9; break;
        case 10: m = xri_ci10; break;
        case 11: m = xri_ci11; break;
        case 12: m = xri_ci12; break;
        case 13: m = xri_ci13; break;
        case 14: m = xri_ci14; break;
        case 15: m = xri_ci15; break;
        case 16: m = xri_ci16; break;
        case 17: m = xri_ci17; break;
        case 18: m = xri_ci18; break;
        case 19: m = xri_ci19; break;
        case 20: m = xri_ci20; break;
        case 21: m = xri_ci21; break;
        case 22: m = xri_ci22; break;
        case 23: m = xri_ci23; break;
        case 24: m = xri_ci24; break;
        case 25: m = xri_ci25; break;
        case 26: m = xri_ci26; break;
        case 27: m = xri_ci27; break;
        case 28: m = xri_ci28; break;
        case 29: m = xri_ci29; break;
        case 30: m = xri_ci30; break;
        case 31: m = xri_ci31; break;
        case 32: m = xri_ci32; break;
        case 33: m = xri_ci33; break;
        case 34: m = xri_ci34; break;
        case 35: m = xri_ci35; break;
        case 36: m = xri_ci36; break;
        case 37: m = xri_ci37; break;
        case 38: m = xri_ci38; break;
        case 39: m = xri_ci39; break;
        case 40: m = xri_ci40; break;
        case 41: m = xri_ci41; break;
        case 42: m = xri_ci42; break;
        case 43: m = xri_ci43; break;
        case 44: m = xri_ci44; break;
        case 45: m = xri_ci45; break;
        case 46: m = xri_ci46; break;
        case 47: m = xri_ci47; break;
        case 48: m = xri_ci48; break;
        case 49: m = xri_ci49; break;
        case 50: m = xri_ci50; break;
        case 51: m = xri_ci51; break;
        case 52: m = xri_ci52; break;
        case 53: m = xri_ci53; break;
        case 54: m = xri_ci54; break;
        case 55: m = xri_ci55; break;
        case 56: m = xri_ci56; break;
        case 57: m = xri_ci57; break;
        case 58: m = xri_ci58; break;
        case 59: m = xri_ci59; break;
        case 60: m = xri_ci60; break;
        case 61: m = xri_ci61; break;
        case 62: m = xri_ci62; break;
        case 63: m = xri_ci63; break;
        case 64: m = xri_ci64; break;
        case 65: m = xri_ci65; break;
        case 66: m = xri_ci66; break;
        case 67: m = xri_ci67; break;
        case 68: m = xri_ci68; break;
        case 69: m = xri_ci69; break;
        case 70: m = xri_ci70; break;
        case 71: m = xri_ci71; break;
        case 72: m = xri_ci72; break;
        case 73: m = xri_ci73; break;
        case 74: m = xri_ci74; break;
        case 75: m = xri_ci75; break;
        case 76: m = xri_ci76; break;
        case 77: m = xri_ci77; break;
        case 78: m = xri_ci78; break;
        case 79: m = xri_ci79; break;
        case 80: m = xri_ci80; break;
        case 81: m = xri_ci81; break;
        case 82: m = xri_ci82; break;
        case 83: m = xri_ci83; break;
        case 84: m = xri_ci84; break;
        case 85: m = xri_ci85; break;
    }
    int e = k % 16;
    return m[e / 4][e % 4];
}

// Unpacked once per frame by the CursorDecode pass (32x32), then sampled with hardware
// bilinear filtering, so the expensive value lookup exists only twice in the effect.
texture XRI_CursorTex { Width = 32; Height = 32; Format = RGBA8; };
sampler XRI_Cursor { Texture = XRI_CursorTex; AddressU = BORDER; AddressV = BORDER; MinFilter = LINEAR; MagFilter = LINEAR; };

float4 PS_CursorDecode(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    int n = (int(pos.y) * 32 + int(pos.x)) * 4;     // first byte of this pixel (R, G, B, A)
    int f = n / 3;
    uint a = uint(CursorF(f));                       // the 4 bytes span at most 2 floats
    uint b = uint(CursorF(f + 1));
    uint lo = n % 3;                                  // byte offset inside float a
    // bytes: a holds bytes 3f..3f+2, b holds 3f+3..3f+5
    uint bytes6[6] = { a & 255u, (a >> 8) & 255u, (a >> 16) & 255u, b & 255u, (b >> 8) & 255u, (b >> 16) & 255u };
    float4 c = float4(bytes6[lo], bytes6[lo + 1], bytes6[lo + 2], bytes6[lo + 3]) / 255.0;
    if (pos.x >= xri_cimg.x || pos.y >= xri_cimg.y)
        c = 0.0;
    return c;
}

// Classic arrow pointer, hotspot at (0, 0), in pixels of a 720-line screen.
static const float2 XRI_ARROW[7] = {
    float2(0.0, 0.0), float2(0.0, 17.0), float2(4.2, 13.2), float2(7.2, 20.0),
    float2(9.9, 18.9), float2(7.0, 12.2), float2(12.2, 12.2)
};

float SegDist(float2 p, float2 a, float2 b)
{
    float2 ab = b - a;
    float t = saturate(dot(p - a, ab) / dot(ab, ab));
    return length(p - a - ab * t);
}

// Blend the arrow cursor over colour col at screen coordinate suv.
float3 DrawCursor(float3 col, float2 suv)
{
    if (xri_cursor.x < 0.5)
        return col;
    if (xri_cimg2.y > 0.5)
    {
        // the game's own cursor picture, at the size gamescope would show it (one picture
        // pixel per glasses pixel), times the Cursor size setting; bilinear filtered
        float texel = BUFFER_HEIGHT / 1080.0 * xri_cimg2.x * max(xri_cursor.y, 0.25);
        float2 q = (suv * float2(BUFFER_WIDTH, BUFFER_HEIGHT) - (float2(xri_mouse) + 0.5)) / texel
                   + xri_cimg.zw - 0.5;
        if (q.x < -1.0 || q.y < -1.0 || q.x > xri_cimg.x || q.y > xri_cimg.y)
            return col;
        float4 c = tex2D(XRI_Cursor, (q + 0.5) / 32.0);   // hardware bilinear
        return col * (1.0 - c.a) + c.rgb;            // premultiplied alpha
    }
    float2 buf = float2(BUFFER_WIDTH, BUFFER_HEIGHT);
    float scale = BUFFER_HEIGHT / 720.0 * max(xri_cursor.y, 0.25);
    float2 p = (suv * buf - (float2(xri_mouse) + 0.5)) / scale;   // in arrow units
    if (p.x < -3.0 || p.y < -3.0 || p.x > 16.0 || p.y > 24.0)
        return col;
    bool inside = false;
    float d = 1e9;
    [unroll] for (int i = 0, j = 6; i < 7; j = i, i++)
    {
        float2 a = XRI_ARROW[i], b = XRI_ARROW[j];
        if ((a.y > p.y) != (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x)
            inside = !inside;
        d = min(d, SegDist(p, a, b));
    }
    float aa = 0.75 / scale + 0.35;                                   // ~1 screen pixel of smoothing
    float outline = 1.0 - smoothstep(1.1, 1.1 + aa, d);              // black border, ~1.1 units
    float fill = inside ? smoothstep(0.0, aa, d - 1.1 + aa) : 0.0;   // white inside the border
    col = lerp(col, float3(0.0, 0.0, 0.0), max(outline, inside ? 1.0 : 0.0) * 0.95);
    return lerp(col, float3(1.0, 1.0, 1.0), fill);
}
// ambient light around the screen: x = intensity (0 = off), y = size (in screen heights)
uniform float2 xri_ambient < source = "xri_ambient"; defaultValue = float2(0.0, 0.35); >;
// intro animation, timed by gamescope's own clock so it is smooth on every frame:
// x = duration in ms (0 = no animation), y = armed (1 while the screen has just appeared)
uniform float2 xri_intro < source = "xri_intro"; defaultValue = float2(0.0, 0.0); >;
// cubic-bezier(x1, y1, x2, y2) timing curve for the intro, as in CSS animations
uniform float4 xri_bezier < source = "xri_bezier"; defaultValue = float4(0.34, 1.56, 0.64, 1.0); >;
// milliseconds since gamescope loaded this effect (the driver loads it fresh each time
// the glARsses screen appears, so 0 = the moment it appeared)
uniform float xri_timer < source = "timer"; >;

// y of a cubic Bezier timing curve at progress x (Newton iterations solve x(t) = x)
float CubicBezier(float x, float4 c)
{
    float t = x;
    [unroll] for (int i = 0; i < 6; i++)
    {
        float u = 1.0 - t;
        float bx = 3.0 * u * u * t * c.x + 3.0 * u * t * t * c.z + t * t * t;
        float dx = 3.0 * u * u * c.x + 6.0 * u * t * (c.z - c.x) + 3.0 * t * t * (1.0 - c.z);
        t = saturate(t - (bx - x) / max(dx, 1e-4));
    }
    float u = 1.0 - t;
    return 3.0 * u * u * t * c.y + 3.0 * u * t * t * c.w + t * t * t;
}

// glow (intensity, size) for this frame: full glow when the screen appears, then along the
// Bezier curve to the user's setting
float2 AmbientNow()
{
    if (xri_intro.x <= 0.0 || xri_intro.y < 0.5)
        return xri_ambient;
    float e = CubicBezier(saturate(xri_timer / xri_intro.x), xri_bezier);
    float2 v = lerp(float2(1.0, 1.0), xri_ambient, e);
    return float2(saturate(v.x), max(v.y, 0.05));
}

// Soft glow outside the screen (like an Ambilight TV). The picture is first shrunk to a tiny
// 32x18 image (each texel averages 64 samples) and blurred again, so the glow only carries
// broad colour regions: no streaks, beams or ghost shapes. Far from the screen it blends into
// the picture's overall colour. On see-through glasses black stays transparent, so the glow is
// the only light added around the screen.
texture XRI_SmallTex { Width = 32; Height = 18; Format = RGBA8; };
sampler XRI_Small { Texture = XRI_SmallTex; AddressU = CLAMP; AddressV = CLAMP; MinFilter = LINEAR; MagFilter = LINEAR; };
texture XRI_GlowTex { Width = 32; Height = 18; Format = RGBA8; };
sampler XRI_Glow { Texture = XRI_GlowTex; AddressU = CLAMP; AddressV = CLAMP; MinFilter = LINEAR; MagFilter = LINEAR; };

float4 PS_GlowDown(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    float2 texel = float2(1.0 / 32.0, 1.0 / 18.0);
    float3 c = 0.0;
    [unroll] for (int i = 0; i < 8; i++)
        [unroll] for (int j = 0; j < 8; j++)
            c += tex2D(XRI_BackBuffer, uv + ((float2(i, j) + 0.5) / 8.0 - 0.5) * texel).rgb;
    return float4(c / 64.0, 1.0);
}

float4 PS_GlowBlur(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    // 5x5 binomial blur on the tiny image (about 2 texels wide)
    float2 texel = float2(1.0 / 32.0, 1.0 / 18.0);
    static const float w[5] = { 1.0, 4.0, 6.0, 4.0, 1.0 };
    float3 c = 0.0;
    [unroll] for (int i = 0; i < 5; i++)
        [unroll] for (int j = 0; j < 5; j++)
            c += w[i] * w[j] * tex2D(XRI_Small, uv + float2(i - 2, j - 2) * texel).rgb;
    return float4(c / 256.0, 1.0);
}

float4 Ambient(float2 suv, float screen_aspect, float2 pos, float2 amb)
{
    float2 edge = saturate(suv);
    float t = saturate(length((suv - edge) * float2(screen_aspect, 1.0)) / max(amb.y, 0.01));
    float fall = 1.0 - t;
    fall = fall * fall * (3.0 - 2.0 * fall);      // smooth start and end, no visible ring
    if (fall <= 0.0)
        return float4(0.0, 0.0, 0.0, 1.0);
    // nearby colour, taken a little inside the picture so the outermost row doesn't dominate
    float3 local = tex2D(XRI_Glow, lerp(edge, 0.5, 0.12)).rgb;
    float3 overall = 0.0;
    [unroll] for (int x = 0; x < 3; x++)
        [unroll] for (int y = 0; y < 3; y++)
            overall += tex2D(XRI_Glow, float2(0.2 + 0.3 * x, 0.2 + 0.3 * y)).rgb;
    overall /= 9.0;
    float3 col = lerp(local, overall, 0.7 * t) * amb.x * fall;
    // tiny dither so the dark end of the gradient doesn't band
    col += (frac(sin(dot(pos, float2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
    return float4(max(col, 0.0), 1.0);
}

float3 qrot(float4 q, float3 v)
{
    float3 u = q.yzw;
    return v + 2.0 * cross(u, cross(u, v) + q.x * v);
}

float4 PS_Glarsses(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    if (xri_screen.y < 0.5)
        return tex2D(XRI_BackBuffer, uv);

    // gamescope letterboxes/pillarboxes this buffer into the glasses' output; work out which
    // part of the field of view this buffer covers so angles stay correct.
    float app_aspect = BUFFER_WIDTH * 1.0 / BUFFER_HEIGHT;
    float2 cover = app_aspect < xri_output.x ? float2(app_aspect / xri_output.x, 1.0)
                                             : float2(1.0, xri_output.x / app_aspect);
    float2 tan_half = xri_fov * cover;

    // ray through this pixel, in head frame
    float3 ray = float3((uv.x * 2.0 - 1.0) * tan_half.x, (1.0 - uv.y * 2.0) * tan_half.y, -1.0);
    float3 dir = qrot(xri_pose, ray);

    float2 half_extent = tan_half * xri_screen.x;
    float2 p;
    if (xri_output.y > 0.5)
    {
        // curved: cylinder of radius 1 around the viewer, same arc width as the flat screen
        float horiz = length(dir.xz);
        p = float2(atan2(dir.x, -dir.z), dir.y / max(horiz, 1e-4));
        half_extent.x = atan(half_extent.x);
    }
    else
    {
        if (dir.z > -1e-4)
            return float4(0.0, 0.0, 0.0, 1.0);
        p = dir.xy * (-1.0 / dir.z);
    }

    float2 suv = float2(0.5 + p.x / (2.0 * half_extent.x), 0.5 - p.y / (2.0 * half_extent.y));
    if (any(suv < 0.0) || any(suv > 1.0))
    {
        float2 amb = AmbientNow();
        if (amb.x > 0.0)
            return Ambient(suv, half_extent.x / half_extent.y, pos.xy, amb);
        return float4(0.0, 0.0, 0.0, 1.0);
    }
    if (xri_debug > 0.5 && (any(suv < 0.004) || any(suv > 0.996)))
        return float4(1.0, 1.0, 0.0, 1.0);
    return float4(DrawCursor(tex2D(XRI_BackBuffer, suv).rgb, suv), 1.0);
}

technique Glarsses
{
    pass CursorDecode
    {
        VertexShader = XRI_FullscreenVS;
        PixelShader = PS_CursorDecode;
        RenderTarget = XRI_CursorTex;
    }
    pass GlowDown
    {
        VertexShader = XRI_FullscreenVS;
        PixelShader = PS_GlowDown;
        RenderTarget = XRI_SmallTex;
    }
    pass GlowBlur
    {
        VertexShader = XRI_FullscreenVS;
        PixelShader = PS_GlowBlur;
        RenderTarget = XRI_GlowTex;
    }
    pass
    {
        VertexShader = XRI_FullscreenVS;
        PixelShader = PS_Glarsses;
    }
}
