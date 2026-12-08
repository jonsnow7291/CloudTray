# Builds the Dolphin overlay plugin without CMake. Needs qt6-base and kio (with headers) and g++.
QT_INC  = /usr/include/qt6
KF_INC  = /usr/include/KF6
INCLUDES = -I$(QT_INC) -I$(QT_INC)/QtCore -I$(QT_INC)/QtGui -I$(KF_INC)/KIOCore -I$(KF_INC)/KIO -I$(KF_INC)/KCoreAddons -I$(KF_INC)
CXXFLAGS = -std=c++20 -O2 -fPIC -Wall -Wextra
LIBS = -lKF6KIOCore -lKF6CoreAddons -lQt6Core
MOC = /usr/lib/qt6/moc
PLUGIN_DIR = /usr/lib/qt6/plugins/kf6/overlayicon

build/nubetray_overlay.so: nubetray_overlay.cpp nubetrayoverlay.json
	mkdir -p build
	$(MOC) -I. $(INCLUDES) nubetray_overlay.cpp -o build/nubetray_overlay.moc
	$(CXX) $(CXXFLAGS) $(INCLUDES) -I. -Ibuild -shared nubetray_overlay.cpp -o $@ $(LIBS)

test: build/nubetray_overlay.so test_overlay.cpp
	$(CXX) $(CXXFLAGS) $(INCLUDES) test_overlay.cpp -o build/test_overlay $(LIBS)
	build/test_overlay $(CURDIR)/build/nubetray_overlay.so $(ARGS)

# needs administrator rights: Dolphin only looks for plugins in the system plugin directory
install: build/nubetray_overlay.so
	install -Dm755 build/nubetray_overlay.so $(PLUGIN_DIR)/nubetray_overlay.so

uninstall:
	rm -f $(PLUGIN_DIR)/nubetray_overlay.so

clean:
	rm -rf build

.PHONY: test install uninstall clean
