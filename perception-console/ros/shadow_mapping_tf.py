"""Feed stamped base odometry to a private SLAM transform stream."""

import rclpy
from tf2_msgs.msg import TFMessage


def odom_transforms(message):
    return [tf for tf in message.transforms
            if tf.header.frame_id == "odom" and tf.child_frame_id == "base_footprint"]


def main():
    rclpy.init()
    node = rclpy.create_node("rbw_shadow_mapping_tf")
    publisher = node.create_publisher(TFMessage, "/rbw/perception_tf", 100)

    def relay(message):
        transforms = odom_transforms(message)
        if transforms:
            publisher.publish(TFMessage(transforms=transforms))

    node.create_subscription(TFMessage, "/tf", relay, 100)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
