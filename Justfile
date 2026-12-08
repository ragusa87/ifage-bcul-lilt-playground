set dotenv-load

mod sonar 'dataset/sonar.ch/justfile'
mod ocr 'dataset/ocr/justfile'

default:
    @just --list

# Run a command inside a subproject, e.g. `just in dataset ls`
in project +cmd:
    cd {{project}} && {{cmd}}
