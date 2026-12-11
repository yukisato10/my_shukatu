import Flutter
import UIKit
import XCTest

class RunnerTests: XCTestCase {

  func testSceneDelegateResolvesInTheBuiltApplication() throws {
    let manifest = try XCTUnwrap(
      Bundle.main.object(forInfoDictionaryKey: "UIApplicationSceneManifest") as? [String: Any]
    )
    XCTAssertEqual(manifest["UIApplicationSupportsMultipleScenes"] as? Bool, false)
    let configurations = try XCTUnwrap(manifest["UISceneConfigurations"] as? [String: Any])
    let scenes = try XCTUnwrap(configurations["UIWindowSceneSessionRoleApplication"] as? [[String: Any]])
    let scene = try XCTUnwrap(scenes.first)
    let className = try XCTUnwrap(scene["UISceneDelegateClassName"] as? String)
    let sceneType = try XCTUnwrap(NSClassFromString(className))
    XCTAssertTrue(sceneType is FlutterSceneDelegate.Type)
    XCTAssertEqual(scene["UISceneStoryboardFile"] as? String, "Main")
  }

  func testAppDelegateUsesTheImplicitEngineLifecycle() throws {
    let delegate = try XCTUnwrap(UIApplication.shared.delegate)
    XCTAssertTrue(delegate is FlutterImplicitEngineDelegate)
  }

}
