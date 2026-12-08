# Builds the Dolphin overlay plugin without CMake. Needs qt6-base and kio (with headers) and g++.
# Each distribution keeps Qt somewhere else, so ask Qt itself
QMAKE  := $(shell command -v qmake6 || command -v qmake-qt6 || echo /usr/lib/qt6/bin/qmake)
QT_INC := $(shell $(QMAKE) -query QT_INSTALL_HEADERS)
KF_INC  = /usr/include/KF6
INCLUDES = -I$(QT_INC) -I$(QT_INC)/QtCore -I$(QT_INC)/QtGui -I$(KF_INC)/KIOCore -I$(KF_INC)/KIO -I$(KF_INC)/KCoreAddons -I$(KF_INC)/KIOWidgets -I$(KF_INC)/KIOGui -I$(QT_INC)/QtWidgets -I$(KF_INC)
# packagers pass their own CXXFLAGS and LDFLAGS (hardening); keep them and add what the plugin needs
CXXFLAGS ?= -O2 -Wall -Wextra
override CXXFLAGS += -std=c++20 -fPIC
LIBS = -lKF6KIOCore -lKF6CoreAddons -lQt6Core
MOC := $(shell $(QMAKE) -query QT_INSTALL_LIBEXECS)/moc
QT_PLUGINS := $(shell $(QMAKE) -query QT_INSTALL_PLUGINS)
PLUGIN_DIR = $(QT_PLUGINS)/kf6/overlayicon
MENU_DIR = $(QT_PLUGINS)/kf6/kfileitemaction

all: build/cloudtray_overlay.so build/cloudtray_menu.so

build/cloudtray_menu.so: cloudtray_menu.cpp cloudtraymenu.json
	mkdir -p build
	$(MOC) -I. $(INCLUDES) cloudtray_menu.cpp -o build/cloudtray_menu.moc
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $(INCLUDES) -I. -Ibuild -shared cloudtray_menu.cpp -o $@ $(LIBS) -lKF6KIOWidgets -lQt6Widgets -lQt6Gui

build/cloudtray_overlay.so: cloudtray_overlay.cpp cloudtrayoverlay.json
	mkdir -p build
	$(MOC) -I. $(INCLUDES) cloudtray_overlay.cpp -o build/cloudtray_overlay.moc
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $(INCLUDES) -I. -Ibuild -shared cloudtray_overlay.cpp -o $@ $(LIBS)

test: build/cloudtray_overlay.so test_overlay.cpp
	$(CXX) $(CXXFLAGS) $(LDFLAGS) $(INCLUDES) test_overlay.cpp -o build/test_overlay $(LIBS)
	build/test_overlay $(CURDIR)/build/cloudtray_overlay.so $(ARGS)

# needs administrator rights: Dolphin only looks for plugins in the system plugin directory
install: all
	install -Dm755 build/cloudtray_overlay.so $(DESTDIR)$(PLUGIN_DIR)/cloudtray_overlay.so
	install -Dm755 build/cloudtray_menu.so $(DESTDIR)$(MENU_DIR)/cloudtray_menu.so

uninstall:
	rm -f $(PLUGIN_DIR)/cloudtray_overlay.so $(MENU_DIR)/cloudtray_menu.so

clean:
	rm -rf build

.PHONY: all test install uninstall clean
