# pptxshader

A shader language that renders to PowerPoint. Write GPU shader-like code in `.ppshader` files, and compile them to `.pptx` presentations.

## Features

- **Pixel grid mode** — fragment-shader style: each grid cell gets a color based on UV coordinates
- **Shape mode** — emit circles, rectangles, lines, and text as PowerPoint shapes
- **PowerPoint animations** — appear, fade, fly_in, grow, spin, wipe with delay/duration control
- **GLSL-inspired syntax** — familiar to shader developers
- **Full math library** — sin, cos, smoothstep, mix, length, normalize, dot, and more
- **HSV color support** — `hsv(hue, sat, val)` for easy color generation

## Installation

```bash
pip install -e ".[dev]"
```

## Quick Start

Create a file `hello.ppshader`:

```glsl
@pixel(grid: 50x40)
shader hello {
    vec4 main(vec2 uv) {
        return vec4(uv.x, uv.y, 0.5, 1.0);
    }
}
```

Compile it:

```bash
pptxshader compile hello.ppshader -o hello.pptx
```

Open `hello.pptx` in PowerPoint to see your gradient!

## Language Reference

### Shader Modes

**Pixel mode** — renders a grid of colored cells:
```glsl
@pixel(grid: 80x60)
shader name {
    vec4 main(vec2 uv) {
        // uv.x and uv.y are in [0, 1]
        return vec4(r, g, b, a);
    }
}
```

**Shape mode** — emits shapes and animations:
```glsl
@shape
shader name {
    void main() {
        circle c = circle(center: vec2(0.5, 0.5), radius: 0.1, color: vec4(1.0, 0.0, 0.0, 1.0));
        emit(c);
        animate(c, "fade", delay: 0.5, duration: 1.0);
    }
}
```

### Types

| Type     | Description                       |
|----------|-----------------------------------|
| `float`  | Floating-point number             |
| `int`    | Integer                           |
| `vec2`   | 2D vector (x, y)                  |
| `vec3`   | 3D vector (x, y, z)              |
| `vec4`   | 4D vector / RGBA color            |
| `bool`   | Boolean (true/false)              |
| `circle` | Circle shape                      |
| `rect`   | Rectangle shape                   |
| `line`   | Line shape                        |
| `text`   | Text shape                        |

### Shape Constructors

```glsl
circle(center: vec2, radius: float, color: vec4)
rect(pos: vec2, size: vec2, color: vec4)
line(start: vec2, end: vec2, color: vec4, width: float)
text(pos: vec2, content: "string", color: vec4, size: float)
```

### Built-in Functions

**Math:** `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `abs`, `floor`, `ceil`, `fract`, `sqrt`, `mod`, `pow`, `min`, `max`, `clamp`, `step`, `smoothstep`, `mix`, `length`, `normalize`, `dot`

**Color:** `hsv(h, s, v)`, `rgb(r, g, b)`, `rgba(r, g, b, a)`

**Casting:** `float(x)`, `int(x)`

### Animations

```glsl
animate(shape, "effect", delay: seconds, duration: seconds);
```

Effects: `"appear"`, `"fade"`, `"fly_in"`, `"grow"`, `"spin"`, `"wipe"`

### Uniforms

```glsl
uniform float time;    // set via --time flag
uniform float myvar;   // custom uniforms
```

Implicit uniforms: `slide_width`, `slide_height`, `time`, `frame`

### Vector Swizzling

```glsl
vec4 color = vec4(1.0, 0.5, 0.0, 1.0);
vec3 rgb = color.rgb;    // (1.0, 0.5, 0.0)
float r = color.r;       // 1.0
vec2 xy = color.xy;      // (1.0, 0.5)
```

## CLI Usage

```
pptxshader compile <input.ppshader> [OPTIONS]

Options:
  -o, --output PATH    Output .pptx file (default: input with .pptx extension)
  --grid WxH           Override pixel grid dimensions
  --time FLOAT         Set the time uniform value
  -v, --verbose        Show verbose compilation output
  --version            Show version
```

## Examples

See the `examples/` directory:

- **gradient.ppshader** — Smooth RGB color gradient (pixel mode)
- **circles.ppshader** — Animated rainbow circle ring (shape mode)
- **mandelbrot.ppshader** — Mandelbrot fractal (pixel mode)

## Limitations

- Pixel grid max recommended size is ~80×60 (PowerPoint slows with >5000 shapes)
- All coordinates are normalized to [0, 1] range
- No recursion support
- Animation timing uses PowerPoint's click-to-advance model

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -v
```
