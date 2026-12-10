.PHONY: build-PlannerFunction

build-PlannerFunction:
	python -m pip install --disable-pip-version-check --no-compile --no-cache-dir \
		--target "$(ARTIFACTS)" ".[api,local-walking]"
	# The API uses Python's Actor binding; CLI tools inflate the ZIP without being called.
	rm -rf "$(ARTIFACTS)/valhalla/bin"
	mkdir -p "$(ARTIFACTS)/data/derived" "$(ARTIFACTS)/data/walking"
	cp -R data/derived/catalog "$(ARTIFACTS)/data/derived/"
	cp -R data/walking/valhalla.json data/walking/tiles "$(ARTIFACTS)/data/walking/"
