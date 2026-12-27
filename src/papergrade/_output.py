"""Keep the previous export readable until its replacement is ready."""

from collections.abc import Collection, Iterable, Iterator
from contextlib import contextmanager
from os import fsdecode
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

InputPaths = str | Path | Iterable[str | Path]


def source_paths(image: Image.Image | None = None, inputs: InputPaths = ()) -> set[Path]:
    """Keep paths absolute so a later change of directory cannot hide an input."""
    if isinstance(inputs, (str, Path)):
        inputs = (inputs,)
    paths = {Path(path).absolute() for path in inputs}
    paths.update(getattr(image, "_papergrade_sources", ()))
    filename = getattr(image, "filename", None)
    if filename:
        paths.add(Path(fsdecode(filename)).absolute())
    return paths


def with_sources(result: Image.Image, source: Image.Image | str | Path) -> Image.Image:
    # This stays on the in-memory object, outside Pillow's exportable metadata.
    if isinstance(source, Image.Image):
        result._papergrade_sources = source_paths(source)
    else:
        result._papergrade_sources = source_paths(inputs=source)
    return result


def check_output(destination: Path, sources: Collection[Path] = ()) -> None:
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise ValueError(f"Choose a regular output file: {destination}")
    if destination.is_file():
        for source in sources:
            if source.is_file() and destination.samefile(source):
                raise ValueError(f"Choose an output different from the input: {destination}")


@contextmanager
def staged_output(destination: Path, *, sources: Collection[Path] = ()) -> Iterator[Path]:
    """Preserve the extension for encoders and keep rename on one filesystem."""
    destination = destination.absolute()
    check_output(destination, sources)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix=".papergrade-", dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        yield staged
        if not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError(f"No data produced for {destination.name}")
        # Writers can learn about more sources while processing frames.
        check_output(destination, sources)
        if destination.is_file():
            staged.chmod(destination.stat().st_mode & 0o777)
        staged.replace(destination)
