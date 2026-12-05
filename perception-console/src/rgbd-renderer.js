import {
  BufferAttribute, BufferGeometry, Color, GridHelper, LineBasicMaterial, LineSegments, OrthographicCamera,
  PerspectiveCamera, Points, PointsMaterial, Scene, SRGBColorSpace, Vector3, WebGLRenderer,
} from 'three';
import { worldPoint, worldTrack } from './rgbd-geometry.js';
import { scenePalette } from './scene-palette.js';

export function createRgbdViewport(host, onLost, worldFrames, sitePoints) {
  const renderer = new WebGLRenderer({ antialias: true });
  const canvas = renderer.domElement;
  canvas.addEventListener('webglcontextlost', onLost);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
  host.appendChild(canvas);

  const scene = new Scene();
  scene.background = new Color(scenePalette.background);
  const perspective = new PerspectiveCamera(44, 1, 0.1, 60);
  const follow = new PerspectiveCamera(54, 1, 0.1, 60);
  perspective.position.set(6.0, 5.8, 4.9);
  perspective.lookAt(0, -0.4, -3.5);
  const overhead = new OrthographicCamera(-5, 5, 5, -5, 0.1, 45);
  overhead.up.set(0, 0, -1);
  overhead.position.set(0, 18, -4.8);
  overhead.lookAt(0, 0, -4.8);
  const grid = new GridHelper(10, 10, 0x647e8c, 0x3a505e);
  grid.position.set(0, -1.5, -4.9);
  const cloud = new Points(new BufferGeometry(),
    new PointsMaterial({ color: 0xb3cfd9, size: 3, sizeAttenuation: false }));
  const ranges = new Points(new BufferGeometry(),
    new PointsMaterial({ color: scenePalette.hazard, size: 10, sizeAttenuation: false, depthTest: false,
      depthWrite: false, transparent: true }));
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
  let site;
  if (sitePoints) {
    site = new Points(new BufferGeometry(), new PointsMaterial({
      vertexColors: true, size: 0.11, opacity: 0.84, transparent: true, depthWrite: false, toneMapped: false,
    }));
    setPoints(site, sitePoints);
    const colors = new Float32Array(sitePoints.length * 3);
    const color = new Color();
    sitePoints.forEach(([, , , red, green, blue], index) => {
      color.setRGB(red / 255, green / 255, blue / 255, SRGBColorSpace);
      colors.set([color.r, color.g, color.b], index * 3);
    });
    site.geometry.setAttribute('color', new BufferAttribute(colors, 3));
    site.visible = false;
    scene.add(site);
  }
  let overheadHalfHeight = 5.2;
  let overheadHalfWidth = 5.2;
  let heading;
  if (worldFrames) {
    const path = worldTrack(worldFrames);
    const track = new LineSegments(new BufferGeometry(), new LineBasicMaterial({ color: 0x67aecf }));
    heading = new LineSegments(new BufferGeometry(), new LineBasicMaterial({ color: 0xe9f2f8 }));
    setPoints(track, path);
    scene.add(track, heading);
    if (path.length) {
      const x = path.map(point => point[0]);
      const z = path.map(point => -point[2]);
      const centreX = (Math.min(...x) + Math.max(...x)) / 2;
      const centreZ = (Math.min(...z) + Math.max(...z)) / 2;
      overheadHalfWidth = Math.max(4, (Math.max(...x) - Math.min(...x)) / 2 + 1.8);
      overheadHalfHeight = Math.max(4, (Math.max(...z) - Math.min(...z)) / 2 + 1.8);
      grid.position.set(centreX, -1.5, centreZ);
      grid.scale.setScalar(2 * Math.max(overheadHalfWidth, overheadHalfHeight) / 10);
      perspective.position.set(centreX + 9, 13.5, centreZ + 15);
      perspective.lookAt(centreX, -0.3, centreZ);
      overhead.position.set(centreX, 24, centreZ);
      overhead.lookAt(centreX, 0, centreZ);
    }
  } else {
    setPoints(origin, [[0, 0, 0]]);
  }
  let camera = perspective;
  const render = () => renderer.render(scene, camera);
  const resize = () => {
    const { clientWidth: width, clientHeight: height } = host;
    if (!width || !height) return;
    const aspect = width / height;
    perspective.aspect = aspect;
    perspective.updateProjectionMatrix();
    follow.aspect = aspect;
    follow.updateProjectionMatrix();
    const halfHeight = worldFrames ? Math.max(overheadHalfHeight, overheadHalfWidth / aspect) : overheadHalfHeight;
    overhead.left = -halfHeight * aspect;
    overhead.right = halfHeight * aspect;
    overhead.top = halfHeight;
    overhead.bottom = -halfHeight;
    overhead.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    render();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(host);

  return {
    show(frame, view, showSite) {
      if (site) site.visible = showSite;
      const place = points => worldFrames
        ? frame.pose ? points.map(point => worldPoint(point, frame.pose)) : []
        : points;
      setPoints(cloud, place(frame.depth ?? []));
      setPoints(ranges, place(frame.ranges));
      if (worldFrames) {
        setPoints(origin, place([[0, 0, 0]]));
        setPoints(heading, place([[0, 0, 0], [0, 0, 0.65]]));
      } else {
        grid.visible = origin.visible = frame.depth !== null;
      }
      camera = view === 'overhead' ? overhead : perspective;
      if (view === 'follow' && frame.pose) {
        const [x, y, z] = worldPoint([0, 0, 0], frame.pose);
        const [aheadX, , aheadZ] = worldPoint([0, 0, 1], frame.pose);
        const direction = new Vector3(aheadX - x, 0, z - aheadZ);
        if (direction.lengthSq() > 1e-6) {
          direction.normalize();
          const offset = new Vector3(-direction.z, 0, direction.x);
          follow.position.set(x, -y + 2.5, -z).addScaledVector(direction, -3.1).addScaledVector(offset, 1.2);
          const target = new Vector3(x, -y - 0.3, -z).addScaledVector(direction, 2.15);
          follow.lookAt(target);
          camera = follow;
        }
      } else if (view === 'follow') {
        camera = overhead;
      }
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
