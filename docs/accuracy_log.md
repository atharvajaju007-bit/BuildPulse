### 2026-12-06 — 2026-12-06_170835_761869, 2026-12-06_175304_637847, 2026-12-06_180519_788922, 2026-12-06_180804_585518, 2026-12-06_181133_006025, 2026-12-06_181744_399776, 2026-12-06_181941_884253, 2026-12-06_182358_743510, 2026-12-06_182828_158880, 2026-12-06_183035_194953, 2026-12-06_192602_751682, 2026-12-06_192749_322068, 2026-12-06_193217_921063, 2026-12-06_193634_419998, SYNTHETIC_shake_1, SYNTHETIC_tap_test_1, SYNTHETIC_water_0_1 *(pipeline test only, not an accuracy result)*
- **Commit:** `3686fb9` | **Runs:** 17 | **Summary:** Rules[acc=0.629858961128311, FAR=0.0, MDR=0.47155768208399784] | ML[acc=0.9969040247678018, FAR=0.008771929824561403, MDR=0.0]
```json
{
  "is_simulator_pipeline_only": true,
  "ml_advisor_status": {
    "available": true,
    "status": "enabled",
    "reason": "ok",
    "has_anomaly_model": true,
    "has_level_model": true,
    "data_source": "mixed_real_and_synthetic_dev",
    "production_ready": false
  },
  "sessions": [
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_170835_761869.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_175304_637847.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_180519_788922.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_180804_585518.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_181133_006025.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_181744_399776.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_181941_884253.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_182358_743510.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_182828_158880.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_183035_194953.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_192602_751682.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_192749_322068.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_193217_921063.csv",
    "C:\\Users\\parth\\Build Pulse\\data\\sessions\\2026-12-06_193634_419998.csv",
    "ml\\synthetic_dev_sessions\\SYNTHETIC_shake_1.csv",
    "ml\\synthetic_dev_sessions\\SYNTHETIC_tap_test_1.csv",
    "ml\\synthetic_dev_sessions\\SYNTHETIC_water_0_1.csv"
  ],
  "per_session": [
    {
      "session": "2026-12-06_170835_761869",
      "n_labeled": 748,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 729,
        "fault_count": 729,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 729,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": 0.0,
        "alert_anomaly_rate": null
      }
    },
    {
      "session": "2026-12-06_175304_637847",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 75,
      "rule_metrics": {
        "evaluated_samples": 27,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 0.2222222222222222,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 21,
            "Moderate": 6,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 0.2222222222222222,
            "f1": 0.3636363636363636
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.7777777777777778,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 27,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 27,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 27,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "2026-12-06_180519_788922",
      "n_labeled": 30,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 11,
        "fault_count": 11,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 11,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": 0.0,
        "alert_anomaly_rate": null
      }
    },
    {
      "session": "2026-12-06_180804_585518",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 12,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": 0.0,
        "alert_anomaly_rate": null
      }
    },
    {
      "session": "2026-12-06_181133_006025",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 73,
      "rule_metrics": {
        "evaluated_samples": 27,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 0.2222222222222222,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 21,
            "Moderate": 6,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 0.2222222222222222,
            "f1": 0.3636363636363636
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.7777777777777778,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 27,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 27,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 27,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.037037037037037035
      }
    },
    {
      "session": "2026-12-06_181744_399776",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 17,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 0.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 9,
            "Moderate": 0,
            "High": 10,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": 0.0,
            "f1": null
          },
          "High": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.47368421052631576,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 19,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.9473684210526315
      }
    },
    {
      "session": "2026-12-06_181941_884253",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 74,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 0.6842105263157895,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 6,
            "Moderate": 0,
            "High": 13,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": 1.0,
            "recall": 0.6842105263157895,
            "f1": 0.8125000000000001
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.3157894736842105,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 19,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.47368421052631576
      }
    },
    {
      "session": "2026-12-06_182358_743510",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 73,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": 0.5789473684210527,
        "alert_anomaly_rate": null
      }
    },
    {
      "session": "2026-12-06_182828_158880",
      "n_labeled": 43,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 24,
        "fault_count": 24,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 24,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 0.9473684210526315,
        "confusion_matrix": {
          "Safe": {
            "Safe": 18,
            "Moderate": 0,
            "High": 1,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 0.9473684210526315,
            "f1": 0.972972972972973
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.05263157894736842,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": 0.0,
        "alert_anomaly_rate": null
      }
    },
    {
      "session": "2026-12-06_183035_194953",
      "n_labeled": 29,
      "skipped_or_invalid_samples": 76,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 10,
        "fault_count": 10,
        "no_data_count": 0,
        "accuracy": 0.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": 0.0,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 1.0,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 10,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 19,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "2026-12-06_192602_751682",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 11,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 0.5789473684210527,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 8,
            "Moderate": 11,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 0.5789473684210527,
            "f1": 0.7333333333333334
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.42105263157894735,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 19,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "2026-12-06_192749_322068",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 75,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 19,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 19,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "2026-12-06_193217_921063",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 75,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 0.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 19,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": 0.0,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 1.0,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 19,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "2026-12-06_193634_419998",
      "n_labeled": 27,
      "skipped_or_invalid_samples": 75,
      "rule_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 8,
        "no_data_count": 0,
        "accuracy": 0.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 8,
            "Moderate": 11,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 0.0,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": 0.0,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.42105263157894735,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 19,
        "abstained_or_unavailable_predictions": 8,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 19
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": 0.0
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 19,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.0
      }
    },
    {
      "session": "SYNTHETIC_shake_1",
      "n_labeled": 20,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 20
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": 0.0
      },
      "ml_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 20
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": 0.0
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 20,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.15
      }
    },
    {
      "session": "SYNTHETIC_tap_test_1",
      "n_labeled": 20,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 20,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 20,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Moderate": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": null,
        "missed_detection_rate": 0.0,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 20,
        "safe_anomaly_rate": null,
        "alert_anomaly_rate": 0.25
      }
    },
    {
      "session": "SYNTHETIC_water_0_1",
      "n_labeled": 20,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 20,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
        "no_data_count": 0,
        "accuracy": 1.0,
        "confusion_matrix": {
          "Safe": {
            "Safe": 20,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Moderate": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "High": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          },
          "Critical": {
            "Safe": 0,
            "Moderate": 0,
            "High": 0,
            "Critical": 0
          }
        },
        "per_class": {
          "Safe": {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0
          },
          "Moderate": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "High": {
            "precision": null,
            "recall": null,
            "f1": null
          },
          "Critical": {
            "precision": null,
            "recall": null,
            "f1": null
          }
        },
        "false_alarm_rate": 0.0,
        "missed_detection_rate": null,
        "critical_detection_delay_s": null
      },
      "ml_anomaly_metrics": {
        "evaluated_samples": 20,
        "safe_anomaly_rate": 0.05,
        "alert_anomaly_rate": null
      }
    }
  ],
  "rule_spread": {
    "accuracy": {
      "mean": 0.629858961128311,
      "std": 0.43099135014453527,
      "min": 0.0,
      "max": 1.0
    },
    "false_alarm_rate": {
      "mean": 0.0,
      "std": 0.0,
      "min": 0.0,
      "max": 0.0
    },
    "missed_detection_rate": {
      "mean": 0.47155768208399784,
      "std": 0.362129281342742,
      "min": 0.0,
      "max": 1.0
    },
    "critical_detection_delay_s": {
      "mean": 0.0,
      "std": 0.0,
      "min": 0.0,
      "max": 0.0
    }
  },
  "ml_spread": {
    "accuracy": {
      "mean": 0.9969040247678018,
      "std": 0.012383900928792583,
      "min": 0.9473684210526315,
      "max": 1.0
    },
    "false_alarm_rate": {
      "mean": 0.008771929824561403,
      "std": 0.0196146313815771,
      "min": 0.0,
      "max": 0.05263157894736842
    },
    "missed_detection_rate": {
      "mean": 0.0,
      "std": 0.0,
      "min": 0.0,
      "max": 0.0
    },
    "critical_detection_delay_s": {
      "mean": 0.0,
      "std": 0.0,
      "min": 0.0,
      "max": 0.0
    }
  }
}
```

### 2026-12-06 — Repeatability, Synthetic Soak, and Real Hardware Bench Observations *(pipeline test only, not a production accuracy result)*
- **Real Sessions Recorded & Validated (15 total in `MANIFEST.csv`, 14 used after excluding `soil_air`):**
  - Added 4 real MPU6050 tilt sessions (`2026-12-06_192602_751682.csv` `tilt_0p5`, `2026-12-06_192749_322068.csv` `tilt_1`, `2026-12-06_193217_921063.csv` `tilt_2`, `2026-12-06_193634_419998.csv` `tilt_5`) with live `ok_mpu=True` after identifying that the bench MPU6050 is wired to `SDA=25 / SCL=26` rather than firmware default `21 / 22`.
  - Updated `ml/models/baseline_dev.json` (`calibrated_h1: false`) with real resting MPU6050 stats (`tilt_x_deg: -4.06°`, `tilt_y_deg: 77.90°`, `vib_g: 0.01 g`) from `236` real recovery samples.
- **Repeatability (`2026-12-06_170835_761869.csv`):** `PASS: 10/10 identical sequences (748 packets)`.
- **Synthetic 30-min Soak (`soak_test.py --duration-min 30`):** `PASS: 720 packets, 0 alerts, 0 faults`.
- **Real 31.1-min Healthy Bench Soak Observation (`2026-12-06_170835_761869.csv`):**
  - Dry `rain_raw=4095` and `soil_raw=4095` stay pinned at exact 12-bit ADC rail `4095` for 20+ consecutive packets while `water_raw`/`mq2_raw`/`temp_c` jitter slightly, triggering `detect_stuck_sensors` `FAULT` on 729 / 748 packets (`MlAdvisor` properly abstains during `FAULT`). Needs firmware/rules resolution before production release.
- **Development Model Metadata (`ml/models/metadata.json`):** `IsolationForest + RandomForestClassifier` trained on 14 real sessions + 40 segregated `ml/synthetic_dev_sessions/SYNTHETIC_*.csv` runs (`1,940` ground-truth rows kept out of `2,576`, `data_source: "mixed_real_and_synthetic_dev"`, `production_ready: false`, `baseline_calibrated_h1: false`, `sklearn_version: "1.9.1"`).


### 2026-12-06 — P6 Vision Laser Tracker Bench Trial (`vision/bench_sample/combined_bench_aligned.mp4`)
- **Setup:** Red laser (`GPIO18`) at measured `L_mm = 1530.0 mm` (`153 cm`), `vision_config_bench.yaml` (`mm_per_px = 0.510204` across `-5 cm..+5 cm` / `196 px`, `reference_x0 = 185.5`, `reference_y0 = 301.89`, tuned red HSV `S >= 60, V >= 190`, `brightness_threshold = 190`).
- **Results (`vision/laser_tool.py`, all 580 frames schema-validated against `contract/schemas/vision.schema.json`):**
  - `0 mm` (`154` frames): `153/154` detected, `mean_dx = +0.05 mm` (std `0.55 mm`), `mean_dy = +0.16 mm`, `mean_tilt = +0.0018 deg`, `mean_conf = 0.671`.
  - `+10 mm` (`128` frames): `128/128` detected, `mean_dx = +11.11 mm` (error `+1.11 mm`, std `0.38 mm`), `mean_dy = -1.24 mm`, `mean_tilt = +0.4159 deg` (expected `+0.3745 deg`), `mean_conf = 0.754`.
  - `+20 mm` (`170` frames): `170/170` detected, `mean_dx = +18.56 mm` (error `-1.44 mm`, std `0.24 mm`), `mean_dy = -2.59 mm`, `mean_tilt = +0.6950 deg` (expected `+0.7489 deg`), `mean_conf = 0.791`.
  - `blocked` (`128` frames): `dot_found = False` in `128/128` frames (`0` false positives).
- **Gap vs planned trials:** Intermediate `+1 / +2 / +5 mm` segments were not separately captured in these 4 clips. Raw uncropped clips also contained a bright red soda can in the lower foreground that triggered false detections under placeholder `S >= 120`; `combined_bench_aligned.mp4` crops to the graph paper and aligns inter-clip camera shifts.
