### 2026-12-06 — 2026-12-06_170835_761869, 2026-12-06_175304_637847, 2026-12-06_180519_788922, 2026-12-06_180804_585518, 2026-12-06_181133_006025, 2026-12-06_181744_399776, 2026-12-06_181941_884253, 2026-12-06_182358_743510, 2026-12-06_182828_158880, 2026-12-06_183035_194953, SYNTHETIC_tilt_5_1, SYNTHETIC_shake_1, SYNTHETIC_water_0_1 *(pipeline test only, not an accuracy result)*
- **Commit:** `97e28e1` | **Runs:** 13 | **Summary:** Rules[acc=0.6252811515969411, FAR=0.0, MDR=0.620718462823726] | ML[acc=0.9959514170040485, FAR=0.008771929824561403, MDR=0.0]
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
    "ml\\synthetic_dev_sessions\\SYNTHETIC_tilt_5_1.csv",
    "ml\\synthetic_dev_sessions\\SYNTHETIC_shake_1.csv",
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
      "session": "SYNTHETIC_tilt_5_1",
      "n_labeled": 20,
      "skipped_or_invalid_samples": 0,
      "rule_metrics": {
        "evaluated_samples": 20,
        "abstained_or_unavailable_predictions": 0,
        "fault_count": 0,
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
            "Safe": 20,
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
        "missed_detection_rate": 1.0,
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
      "mean": 0.6252811515969411,
      "std": 0.43714235802793794,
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
      "mean": 0.620718462823726,
      "std": 0.3457778798943914,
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
      "mean": 0.9959514170040485,
      "std": 0.014024702895294568,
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

### 2026-12-06 — Repeatability, Synthetic Soak, and Real-Bench Observations *(pipeline test only, not a production accuracy result)*
- **Repeatability (`2026-12-06_170835_761869.csv`):** `PASS: 10/10 identical sequences (748 packets)` with `baseline_dev.json`.
- **Synthetic 30-min Soak (`soak_test.py --duration-min 30`):** `PASS: 720 packets, 0 alerts, 0 faults`.
- **Real 31.1-min Healthy Bench Soak Observation (`2026-12-06_170835_761869.csv`):**
  - Dry `rain_raw=4095` and `soil_raw=4095` stay pinned at exact 12-bit ADC rail `4095` for 20+ consecutive packets while `water_raw`/`mq2_raw`/`temp_c` jitter slightly.
  - Because `detect_stuck_sensors(..., window=20)` marks flat channels as stuck, 729 of 748 packets enter `FAULT` (`abstained_or_unavailable_predictions: 729`, `fault_count: 729`), and `MlAdvisor` properly abstains during `FAULT` (`ml_metrics.evaluated_samples: 19`).
  - Hardware/rules review required before production baseline calibration (e.g., whether `rain_raw=4095` / `soil_raw=4095` at exact dry rail should be excluded from stuck-sensor detection or require `rain`/`soil` ADC dither).
- **Development Model Metadata:** `ml/models/` contains `IsolationForest + RandomForestClassifier` trained on 10 real CSVs (`e7fea82`, `soil_air` excluded per `docs/state_level_map.md`) + 44 segregated `ml/synthetic_dev_sessions/SYNTHETIC_*.csv` runs (`data_source: "mixed_real_and_synthetic_dev"`, `production_ready: false`, `baseline_calibrated_h1: false`, `sklearn_version: "1.9.1"`).

