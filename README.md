# bcul-ifage

## Layout

| Folder        | Purpose                                              |
| ------------- | ---------------------------------------------------- |
| `dataset/`    | Data collection, cleaning and versioning             |
| `training/`   | Model training and evaluation                        |
| `inference/`  | Running trained models on new inputs                 |

Each subproject is self-contained (its own dependencies, tests and README).
Data flows one way: `dataset` → `training` → `inference`.

## Usage

Commands go through [just](https://github.com/casey/just):

```sh
just            # list recipes
just in dataset ls
```
