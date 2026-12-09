EXE ?= trident
ARCH ?= native
GPU ?= 0
CXXFLAGS ?= -O3 -std=c++20 -march=$(ARCH) -DNDEBUG -flto -pthread -Wall -Wextra
ifeq ($(GPU),1)
  CXXFLAGS += -DTRIDENT_OPENCL -I../third_party/opencl
  ifneq ($(shell uname -s),Darwin)
    LDFLAGS += -ldl
  endif
endif
SOURCES := $(wildcard src/*.cpp)
HEADERS := $(wildcard src/*.h)

# `nexarch` (the engine's old name) stays as a link to `trident` so older scripts keep working.
$(EXE): $(SOURCES) $(HEADERS)
	$(CXX) $(CXXFLAGS) $(SOURCES) -o $@ $(LDFLAGS)
	@if [ "$@" = "trident" ]; then ln -sfn trident nexarch; fi

clean:
	rm -f $(EXE)

cpu:
	$(MAKE) GPU=0 ARCH=x86-64-v2 EXE=trident-cpu

cpu-avx2:
	$(MAKE) GPU=0 ARCH=x86-64-v3 EXE=trident-cpu-avx2

gpu:
	$(MAKE) GPU=1 ARCH=x86-64-v3 EXE=trident-gpu

.PHONY: clean cpu cpu-avx2 gpu
