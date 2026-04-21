"""CLI entry point for pptxshader."""

from __future__ import annotations
from pathlib import Path

import click

from .analyzer import Analyzer
from .compiler import Compiler
from .errors import PPShaderError
from .lexer import Lexer
from .parser import Parser
from .renderer import Renderer


@click.group()
@click.version_option(package_name="pptxshader")
def main() -> None:
    """pptxshader — A shader language that renders to PowerPoint."""
    pass


@main.command()
@click.argument("input_file", type=click.Path(exists=True, path_type=Path))
@click.option("-o", "--output", type=click.Path(path_type=Path), default=None,
              help="Output .pptx file path (default: input name with .pptx extension)")
@click.option("--grid", type=str, default=None,
              help="Override pixel grid dimensions (e.g., '40x30')")
@click.option("--time", type=float, default=0.0,
              help="Set the 'time' uniform value")
@click.option("-v", "--verbose", is_flag=True, help="Show verbose output")
def compile(input_file: Path, output: Path | None, grid: str | None,
            time: float, verbose: bool) -> None:
    """Compile a .ppshader file to a PowerPoint presentation."""
    if output is None:
        output = input_file.with_suffix(".pptx")

    source = input_file.read_text(encoding="utf-8")

    try:
        # Lex
        if verbose:
            click.echo(f"Lexing {input_file}...")
        tokens = Lexer(source, str(input_file)).tokenize()
        if verbose:
            click.echo(f"  {len(tokens)} tokens")

        # Parse
        if verbose:
            click.echo("Parsing...")
        ast = Parser(tokens).parse()
        if verbose:
            click.echo(f"  {len(ast.shaders)} shader(s)")

        # Override grid if specified
        if grid:
            parts = grid.lower().split("x")
            if len(parts) == 2:
                from .ast_nodes import PixelAnnotation
                w, h = int(parts[0]), int(parts[1])
                for shader in ast.shaders:
                    if isinstance(shader.annotation, PixelAnnotation):
                        shader.annotation.grid_w = w
                        shader.annotation.grid_h = h

        # Analyze
        if verbose:
            click.echo("Analyzing...")
        Analyzer().analyze(ast)

        # Compile
        if verbose:
            click.echo("Compiling...")
        uniforms = {"time": time}
        ops = Compiler().compile(ast, uniforms)
        if verbose:
            click.echo(f"  {len(ops)} render operations")

        # Render
        if verbose:
            click.echo(f"Rendering to {output}...")
        Renderer().render(ops, output)

        click.echo(f"✓ {output} ({len(ops)} ops)")

    except PPShaderError as e:
        click.echo(f"Error: {e}", err=True)
        raise SystemExit(1)


@main.command()
@click.argument("input_file", type=click.Path(exists=True, path_type=Path))
@click.option("-o", "--output", type=click.Path(path_type=Path), default=None,
              help="Output .pptx file (default: input_fx.pptx)")
@click.option("--reflection/--no-reflection", default=True, help="Add reflection effect")
@click.option("--glow/--no-glow", default=False, help="Add glow effect")
@click.option("--shadow/--no-shadow", default=False, help="Add drop shadow")
@click.option("--gradient-floor/--no-gradient-floor", "gradient_floor", default=True,
              help="Add gradient floor")
@click.option("--reflection-opacity", type=float, default=0.4,
              help="Reflection start opacity (0-1)")
@click.option("--reflection-height", type=float, default=0.55,
              help="Reflection height ratio (0-1)")
@click.option("--glow-radius", type=float, default=8.0,
              help="Glow radius in points")
@click.option("--glow-color", type=str, default="4472C4",
              help="Glow color hex (e.g., FF0000)")
@click.option("--glow-opacity", type=float, default=0.6,
              help="Glow opacity (0-1)")
@click.option("--floor-height", type=float, default=0.15,
              help="Gradient floor height ratio (0-1)")
@click.option("--floor-color", type=str, default="000000",
              help="Floor color hex")
@click.option("-s", "--shader", "shader_file", type=click.Path(exists=True, path_type=Path),
              default=None, help="Load FX config from a .ppshader file")
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
def fx(input_file: Path, output: Path | None, reflection: bool, glow: bool,
       shadow: bool, gradient_floor: bool, reflection_opacity: float,
       reflection_height: float, glow_radius: float, glow_color: str,
       glow_opacity: float, floor_height: float, floor_color: str,
       shader_file: Path | None, verbose: bool) -> None:
    """Apply visual effects to an existing PowerPoint file.

    Adds reflection, glow, shadow, and gradient floor effects to shapes.
    """
    from .fx import (
        FXConfig, GlowConfig, GradientFloorConfig, ReflectionConfig,
        ShadowConfig, apply_fx,
    )

    if output is None:
        output = input_file.with_stem(input_file.stem + "_fx")

    def parse_hex(h: str) -> tuple[int, int, int]:
        h = h.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    def vec3_to_rgb(v) -> tuple[int, int, int]:
        """Convert a Vec3 value (0-1 floats) to (0-255) RGB tuple."""
        from .compiler import Vec
        if isinstance(v, Vec):
            return (int(v[0] * 255), int(v[1] * 255), int(v[2] * 255))
        return (0, 0, 0)

    # If a shader file is provided, compile it to extract config values
    if shader_file is not None:
        from .compiler import Compiler, Vec
        from .lexer import Lexer
        from .parser import Parser as ShaderParser
        from .analyzer import Analyzer

        source = shader_file.read_text(encoding="utf-8")
        tokens = Lexer(source, str(shader_file)).tokenize()
        ast = ShaderParser(tokens).parse()
        Analyzer().analyze(ast)

        # Evaluate all zero-arg functions to get config values
        comp = Compiler()
        comp._env = {"time": 0.0, "frame": 0, "slide_width": 1.0, "slide_height": 1.0}
        comp._functions = {}
        for shader in ast.shaders:
            for fn in shader.functions:
                comp._functions[fn.name] = fn

        def get_val(name: str, default=0.0):
            if name in comp._functions:
                return comp._call_function(comp._functions[name], [])
            return default

        config = FXConfig(
            reflection=ReflectionConfig(
                enabled=True,
                start_opacity=float(get_val("reflection_opacity", 0.4)),
                end_position=float(get_val("reflection_height", 0.55)),
                blur_radius_pt=float(get_val("reflection_blur", 0.5)),
                distance_pt=float(get_val("reflection_gap", 2.0)),
            ),
            glow=GlowConfig(
                enabled="glow_radius" in comp._functions,
                radius_pt=float(get_val("glow_radius", 8.0)),
                color=vec3_to_rgb(get_val("glow_color", Vec(0.27, 0.45, 0.77))),
                opacity=float(get_val("glow_opacity", 0.6)),
            ),
            gradient_floor=GradientFloorConfig(
                enabled="floor_height" in comp._functions,
                height_ratio=float(get_val("floor_height", 0.15)),
                color=vec3_to_rgb(get_val("floor_color", Vec(0.0, 0.0, 0.0))),
                start_opacity=float(get_val("floor_opacity", 0.8)),
            ),
            shadow=ShadowConfig(
                enabled="shadow_blur" in comp._functions,
                blur_pt=float(get_val("shadow_blur", 6.0)),
                opacity=float(get_val("shadow_opacity", 0.5)),
            ),
        )
        if verbose:
            click.echo(f"Loaded FX config from {shader_file}")
    else:
        config = FXConfig(
            reflection=ReflectionConfig(
                enabled=reflection,
                start_opacity=reflection_opacity,
                end_position=reflection_height,
            ),
            glow=GlowConfig(
                enabled=glow,
                radius_pt=glow_radius,
                color=parse_hex(glow_color),
                opacity=glow_opacity,
            ),
            gradient_floor=GradientFloorConfig(
                enabled=gradient_floor,
                height_ratio=floor_height,
                color=parse_hex(floor_color),
            ),
            shadow=ShadowConfig(enabled=shadow),
        )

    if verbose:
        effects = []
        if reflection: effects.append("reflection")
        if glow: effects.append("glow")
        if shadow: effects.append("shadow")
        if gradient_floor: effects.append("gradient floor")
        click.echo(f"Applying effects: {', '.join(effects)}")
        click.echo(f"Input:  {input_file}")
        click.echo(f"Output: {output}")

    stats = apply_fx(input_file, output, config)
    click.echo(
        f"✓ {output} — {stats['slides']} slide(s), "
        f"{stats['shapes_modified']} shapes, "
        f"{stats['effects_applied']} effects applied"
    )


@main.command()
@click.option("-p", "--port", type=int, default=5555, help="Server port")
@click.option("--host", type=str, default="127.0.0.1", help="Server host")
def editor(port: int, host: str) -> None:
    """Launch the live editor in your browser."""
    import webbrowser
    from .editor import run_editor

    url = f"http://{host}:{port}"
    click.echo(f"🎨 pptxshader editor starting at {url}")
    webbrowser.open(url)
    run_editor(host=host, port=port)


if __name__ == "__main__":
    main()
