from rich.console import Console


def print_metrics(console: Console, metrics: dict) -> None:
    for subset in ("all", "pinned"):
        for field, values in metrics[subset].items():
            if values["labelled"]:
                console.print(f"{metrics['split']:4} {subset:6} {field:6} accuracy {values['accuracy']:.3f}  "
                              f"precision {values['precision'] or 0:.3f}  ({values['correct']}/{values['labelled']})")
