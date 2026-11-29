import {
  BufferAttribute, BufferGeometry, Color, GridHelper, OrthographicCamera, PerspectiveCamera,
  Points, PointsMaterial, Scene, WebGLRenderer,
} from 'three';

export function createRgbdViewport(host, onLost) {
  const renderer = new WebGLRenderer({ antialias: true });
  const canvas = renderer.domElement;
  canvas.addEventListener('webglcontextlost', onLost);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
  host.appendChild(canvas);

  const scene = new Scene();
  scene.background = new Color(0x182127);
  const perspective = new PerspectiveCamera(44, 1, 0.1, 60);
  perspective.position.set(6.0, 5.8, 4.9);
  perspective.lookAt(0, -0.4, -3.5);
  const overhead = new OrthographicCamera(-5, 5, 5, -5, 0.1, 45);
  overhead.up.set(0, 0, -1);
  overhead.position.set(0, 18, -4.8);
  overhead.lookAt(0, 0, -4.8);
  const grid = new GridHelper(10, 10, 0x4a6272, 0x2c3a43);
  grid.position.set(0, -1.5, -4.9);
  const cloud = new Points(new BufferGeometry(), new PointsMaterial({ color: 0x98b9c8, size: 0.09 }));
  const ranges = new Points(new BufferGeometry(),
    new PointsMaterial({ color: 0xffad60, size: 10, sizeAttenuation: false, depthTest: false }));
  ranges.renderOrder = 2;
  const origin = new Points(new BufferGeometry(),
    new PointsMaterial({ color: 0xe9f2f8, size: 6, sizeAttenuation: false }));
  scene.add(grid, cloud, ranges, origin);

  function setPoints(layer, xyz) {
    layer.geometry.dispose();
    layer.geometry = new BufferGeometry();
    const values = new Float32Array(xyz.length * 3);
    xyz.forEach(([x, y, z], index) => values.set([x, -y, -z], index * 3));
    layer.geometry.setAttribute('position', new BufferAttribute(values, 3));
  }
  setPoints(origin, [[0, 0, 0]]);
  let camera = perspective;
  const render = () => renderer.render(scene, camera);
  const resize = () => {
    const { clientWidth: width, clientHeight: height } = host;
    if (!width || !height) return;
    const aspect = width / height;
    perspective.aspect = aspect;
    perspective.updateProjectionMatrix();
    overhead.left = -5.2 * aspect;
    overhead.right = 5.2 * aspect;
    overhead.top = 5.2;
    overhead.bottom = -5.2;
    overhead.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    render();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(host);

  return {
    show(frame, view) {
      setPoints(cloud, frame.depth ?? []);
      setPoints(ranges, frame.ranges);
      grid.visible = origin.visible = frame.depth !== null;
      camera = view === 'overhead' ? overhead : perspective;
      render();
    },
    dispose() {
      observer.disconnect();
      canvas.removeEventListener('webglcontextlost', onLost);
      for (const layer of scene.children) {
        layer.geometry.dispose();
        layer.material.dispose();
      }
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
  };
}
