// USB screen frames only. Input travels separately over the existing BLE HID session.
#import <AVFoundation/AVFoundation.h>
#import <CoreMediaIO/CMIOHardware.h>
#import <CoreImage/CoreImage.h>
#import <unistd.h>

@interface FrameSink : NSObject <AVCaptureVideoDataOutputSampleBufferDelegate>
@property(nonatomic,strong) CIContext *context;
@property(atomic) BOOL received;
@end

@implementation FrameSink
- (void)captureOutput:(AVCaptureOutput *)output didOutputSampleBuffer:(CMSampleBufferRef)sample
       fromConnection:(AVCaptureConnection *)connection {
    @autoreleasepool {
        CVPixelBufferRef buffer = CMSampleBufferGetImageBuffer(sample);
        if (!buffer) return;
        CIImage *frame = [CIImage imageWithCVPixelBuffer:buffer];
        CGColorSpaceRef rgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        NSData *jpeg = [self.context JPEGRepresentationOfImage:frame colorSpace:rgb
                         options:@{(__bridge NSString *)kCGImageDestinationLossyCompressionQuality: @0.88}];
        CGColorSpaceRelease(rgb);
        if (!jpeg.length) return;
        uint32_t header = htonl((uint32_t)jpeg.length);
        if (fwrite(&header, sizeof(header), 1, stdout) != 1 ||
            fwrite(jpeg.bytes, 1, jpeg.length, stdout) != jpeg.length || fflush(stdout)) exit(1);
        self.received = YES;
    }
}
@end

static int fail(NSString *reason) {
    fprintf(stderr, "DDTool: %s\n", reason.UTF8String);
    return 1;
}

int main(void) {
    @autoreleasepool {
        CMIOObjectPropertyAddress addr = {kCMIOHardwarePropertyAllowScreenCaptureDevices,
            kCMIOObjectPropertyScopeGlobal, kCMIOObjectPropertyElementMain};
        UInt32 enable = 1;
        CMIOObjectSetPropertyData(kCMIOObjectSystemObject, &addr, 0, NULL, sizeof(enable), &enable);
        // iOS screen sources advertise muxed media. Never fall back to a webcam.
        AVCaptureDevice *phone = nil;
        for (int i=0; i<32 && !phone; i++) {
            [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.25]];
            for (AVCaptureDevice *d in [AVCaptureDevice devicesWithMediaType:AVMediaTypeMuxed]) {
                if (!d.connected || (d.transportType != 'usb ' && ![d.modelID hasPrefix:@"iOS"])) continue;
                if (phone) return fail(@"请只连接一台 iPhone 或 iPad。");
                phone = d;
            }
        }
        if (!phone) return fail(@"未发现 USB 屏幕源。请解锁 iPhone、信任此 Mac，并检查数据线。");
        NSError *error = nil;
        AVCaptureDeviceInput *input = [AVCaptureDeviceInput deviceInputWithDevice:phone error:&error];
        if (!input) return fail(error.localizedDescription ?: @"无法读取屏幕，请检查系统相机权限。");
        AVCaptureSession *session = [AVCaptureSession new];
        if (![session canAddInput:input]) return fail(@"屏幕源不可用，请关闭其他采集软件。");
        [session addInput:input];
        AVCaptureVideoDataOutput *video = [AVCaptureVideoDataOutput new];
        video.alwaysDiscardsLateVideoFrames = YES;
        video.videoSettings = @{(id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA)};
        FrameSink *sink = [FrameSink new];
        sink.context = [CIContext contextWithOptions:nil];
        [video setSampleBufferDelegate:sink queue:dispatch_queue_create("ddtool.usb", DISPATCH_QUEUE_SERIAL)];
        if (![session canAddOutput:video]) return fail(@"该设备暂不支持 USB 视频输出。");
        [session addOutput:video];
        [session startRunning];
        NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:15];
        while (session.running && phone.connected && getppid()!=1) {
            [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.25]];
            if (!sink.received && deadline.timeIntervalSinceNow < 0) break;
        }
        [session stopRunning];
        return fail(sink.received ? @"USB 投屏已断开。" : @"未收到画面，请检查权限、重新插线或尝试 AirPlay。");
    }
}
