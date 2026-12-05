from array import array
import math
import unittest

from PySide6.QtMultimedia import QAudioFormat

from player.audio import GainProcessor, AudioRing


def format_for(sample_format=QAudioFormat.Float,channels=2):
    fmt=QAudioFormat();fmt.setSampleRate(48000);fmt.setChannelCount(channels);fmt.setSampleFormat(sample_format)
    return fmt


class AudioTests(unittest.TestCase):
    def test_true_five_times_pcm_amplitude(self):
        processor=GainProcessor();processor.gain=5.0
        samples=array('f',[.01,-.02,.03,-.04]*100)
        result=array('f');result.frombytes(processor.process(samples.tobytes(),format_for()))
        for before,after in zip(samples,result):
            self.assertAlmostEqual(after,before*5,places=6)
        before_rms=math.sqrt(sum(x*x for x in samples)/len(samples))
        after_rms=math.sqrt(sum(x*x for x in result)/len(result))
        self.assertAlmostEqual(after_rms/before_rms,5.0,places=5)

    def test_limiter_prevents_overflow_and_preserves_sign(self):
        processor=GainProcessor();processor.gain=5
        samples=array('h',[32760,-32760,1000,-1000])
        result=array('h');result.frombytes(processor.process(samples.tobytes(),format_for(QAudioFormat.Int16)))
        self.assertGreater(result[0],0);self.assertLess(result[1],0)
        self.assertTrue(all(-32768<=x<=32767 for x in result))
        self.assertEqual(result[2],5000);self.assertEqual(result[3],-5000)

    def test_mute_and_unsigned_silence(self):
        processor=GainProcessor();processor.muted=True
        self.assertEqual(processor.process(array('f',[.2,-.2]).tobytes(),format_for()),b'\0'*8)
        self.assertEqual(processor.process(bytes([255,0,200,50]),format_for(QAudioFormat.UInt8)),bytes([128]*4))

    def test_rate_processing_preserves_pitch_duration_and_channels(self):
        fmt = format_for()
        frequency = 440
        frame_count = 48000
        samples = array('f')
        for index in range(frame_count):
            value = .1 * math.sin(2 * math.pi * frequency * index / fmt.sampleRate())
            samples.extend((value, -value))
        for rate in [.25, .5, .75, 1, 1.25, 2, 4]:
            with self.subTest(rate=rate):
                processor = GainProcessor()
                processor.rate = rate
                result = array('f')
                for start in range(0, len(samples), 2048):
                    result.frombytes(processor.process(samples[start:start+2048].tobytes(), fmt))
                result.frombytes(processor.process(b'', fmt, final=True))
                self.assertAlmostEqual(len(result)//2, frame_count/rate, delta=fmt.sampleRate()*.07)
                left, right = result[::2], result[1::2]
                self.assertLess(max(abs(a+b) for a, b in zip(left, right)), .001)
                middle = left[len(left)//4:3*len(left)//4]
                crossings = sum(a <= 0 < b for a, b in zip(middle, middle[1:]))
                measured = crossings*fmt.sampleRate()/len(middle)
                self.assertAlmostEqual(measured, frequency, delta=12)

    def test_ring_seek_flush_does_not_replay_old_audio(self):
        ring=AudioRing()
        ring.push(b'old-audio')
        self.assertEqual(bytes(ring.read(3)),b'old')
        ring.clear();ring.push(b'new-audio')
        self.assertEqual(bytes(ring.read(20)),b'new-audio')
        self.assertEqual(ring.bytesAvailable(),0)
